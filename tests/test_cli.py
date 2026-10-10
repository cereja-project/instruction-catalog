import json
import os
import subprocess
import sys

from instruction_catalog import Catalog
from instruction_catalog.cli import main


def test_new_validate_and_no_overwrite(tmp_path, capsys):
    root = tmp_path / "catalog"
    assert main(["new", "explain_text", "--catalog", str(root)]) == 0
    created = json.loads(capsys.readouterr().out)
    assert created["status"] == "draft"
    assert Catalog.from_path(root).describe("explain_text")["status"] == "draft"
    original = (root / "manifests/explain_text.json").read_bytes()
    assert main(["new", "explain_text", "--catalog", str(root)]) == 2
    assert "already_exists" in capsys.readouterr().err
    assert (root / "manifests/explain_text.json").read_bytes() == original
    assert main(["validate", "--catalog", str(root)]) == 0
    assert json.loads(capsys.readouterr().out)["model_qualified"] is False


def test_preview_uses_only_explicit_input(tmp_path, capsys):
    input_path = tmp_path / "input.json"
    value = {"content": "{{ literal }}", "parameters": {"target_language": "English"}}
    input_path.write_text(json.dumps(value), encoding="utf-8")
    assert main(["preview", "translate_text", "--input", str(input_path)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["input_data"] == value
    assert "{{ literal }}" not in result["instruction"]


def test_invalid_file_does_not_echo_secrets(tmp_path, capsys):
    path = tmp_path / "input.json"
    path.write_text('{"content":"SECRET_VALUE","parameters":{},"unknown":"SECRET_VALUE"}', encoding="utf-8")
    assert main(["preview", "summarize_text", "--input", str(path)]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "SECRET_VALUE" not in captured.err


def test_new_rejects_path_traversal(tmp_path, capsys):
    assert main(["new", "../escape", "--catalog", str(tmp_path / "catalog")]) == 2
    assert "invalid_identifier" in capsys.readouterr().err
    assert not (tmp_path / "catalog").exists()


def test_module_cli_from_outside_repository(tmp_path):
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    result = subprocess.run([sys.executable, "-m", "instruction_catalog", "validate"],
                            cwd=tmp_path, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["instructions"] == 8


def test_cli_uses_manifest_default(tmp_path, capsys):
    from test_catalog import default_catalog
    catalog = default_catalog(single=True)
    root = tmp_path / "data"
    for name, text in catalog._resources.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    input_file = tmp_path / "input.json"
    input_file.write_text(json.dumps({"content": "text", "parameters": {"target_language": "en"}}), encoding="utf-8")
    assert main(["preview", "translate_text", "--catalog", str(root), "--input", str(input_file)]) == 0
    assert json.loads(capsys.readouterr().out)["profile"] == "deep"


def test_new_rejects_base_before_writing(tmp_path, capsys):
    for existing in (False, True):
        root = tmp_path / str(existing)
        if existing:
            assert main(["new", "example", "--catalog", str(root)]) == 0
            capsys.readouterr()
        before = {path.relative_to(root): path.read_bytes() for path in root.rglob("*") if path.is_file()}
        assert main(["new", "base", "--catalog", str(root)]) == 2
        assert "invalid_identifier" in capsys.readouterr().err
        assert before == {path.relative_to(root): path.read_bytes() for path in root.rglob("*") if path.is_file()}
        assert existing or not root.exists()



def test_evaluate_cli_exit_zero_is_not_qualification(tmp_path, capsys):
    from test_evaluation import outputs_for
    from test_evidence_binding import execution
    catalog = Catalog()
    profile_file = tmp_path / "profile.json"
    profile_file.write_text(json.dumps(execution().to_dict()), encoding="utf-8")
    output_file = tmp_path / "outputs.json"
    for identifier, status in (("translate_text", "pending_review"), ("plan_task", "failed")):
        output_file.write_text(json.dumps(outputs_for(catalog, identifier)), encoding="utf-8")
        args = ["evaluate", identifier, "--outputs", str(output_file), "--execution-profile", str(profile_file)]
        assert main(args) == 0
        report = json.loads(capsys.readouterr().out)
        assert report["schema_version"] == 2
        assert report["status"] == status and report["qualification"] == "blocked"
        assert report["pilot_accepted"] is False


def test_evaluate_cli_rejects_stale_review_and_legacy_format(tmp_path, capsys):
    from test_evaluation import outputs_for
    from test_evidence_binding import execution, bound_review
    catalog = Catalog()
    outputs = outputs_for(catalog)
    review = bound_review(catalog, "translate_text", outputs)
    outputs[next(iter(outputs))]["text"] += " Changed output."
    files = {"outputs": outputs, "execution-profile": execution().to_dict(), "review": review}
    args = ["evaluate", "translate_text"]
    for field, value in files.items():
        path = tmp_path / (field + ".json")
        path.write_text(json.dumps(value), encoding="utf-8")
        args += ["--" + field, str(path)]
    assert main(args) == 2
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "review_mismatch"
    (tmp_path / "review.json").write_text(json.dumps({"reviewed_by": "name", "cases": {}}), encoding="utf-8")
    assert main(args) == 2
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "invalid_evaluation"
