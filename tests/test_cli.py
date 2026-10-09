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
    assert json.loads(result.stdout)["instructions"] == 3
