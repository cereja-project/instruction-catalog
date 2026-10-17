from copy import deepcopy
import json

import pytest

from instruction_catalog import (Catalog, InstructionSource, create_lock,
                                 verify_evolution, verify_lock)
from instruction_catalog.cli import main
from test_sources import error_code, owner


CONSUMER = "evolution-test"


def write_manifest(root, manifest):
    (root / "instructions.json").write_text(json.dumps(manifest), encoding="utf-8")


def test_unchanged_evolution_is_read_only_and_is_not_acceptance(tmp_path):
    owner(tmp_path)
    refs = InstructionSource.from_path(tmp_path).references()
    previous = create_lock(CONSUMER, refs)
    original = deepcopy((previous, refs))
    report = verify_evolution(previous, refs)
    assert report == {
        "valid": True, "consumer": CONSUMER, "verification": "instruction_evolution",
        "model_qualified": False, "consumer_accepted": False,
        "changes": {"consumer": CONSUMER, "added": [], "removed": [], "changed": []},
        "review_required": False, "review": {"removed": [], "changed": []},
    }
    assert (previous, refs) == original


@pytest.mark.parametrize("change", ["text", "add_resource", "remove_resource", "contract",
                                    "contract_version", "kind", "repository", "entrypoint"])
def test_source_rejects_reused_versions_even_when_candidate_is_relocked(tmp_path, change):
    manifest = owner(tmp_path)
    previous = create_lock(CONSUMER, InstructionSource.from_path(tmp_path).references())
    instruction = manifest["instructions"][0]
    if change == "text":
        (tmp_path / instruction["entrypoint"]).write_text("Changed instruction.\n", encoding="utf-8")
    elif change == "add_resource":
        (tmp_path / "references/extra.md").write_text("Additional guidance.\n", encoding="utf-8")
        instruction["dependencies"].append("references/extra.md")
    elif change == "remove_resource":
        instruction["dependencies"] = []
    elif change == "contract":
        instruction["contract"]["tools"] = "changed authority"
    elif change == "contract_version":
        instruction["contract_version"] = "2"
    elif change == "kind":
        instruction["kind"] = "agent_guidance"
    elif change == "repository":
        manifest["source"]["repository"] = "https://github.com/example/new-owner"
    else:
        instruction["entrypoint"] = "skills/evolve/RENAMED.md"
        (tmp_path / instruction["entrypoint"]).write_text("Renamed resource.\n", encoding="utf-8")
    write_manifest(tmp_path, manifest)
    refs = InstructionSource.from_path(tmp_path).references()
    fraudulent_candidate = create_lock(CONSUMER, refs)
    assert verify_lock(fraudulent_candidate, refs, consumer=CONSUMER)["valid"]
    error_code("version_reused", lambda: verify_evolution(previous, refs, consumer=CONSUMER))


@pytest.mark.parametrize("path", ["templates/translate_text.md.j2", "blocks/fidelity.md.j2",
                                  "cases/translate_text.json"])
def test_catalog_effective_resources_cannot_reuse_instruction_versions(path):
    catalog = Catalog()
    previous = create_lock(CONSUMER, catalog.references())
    resources = dict(catalog._resources)
    resources[path] += "\n"  # Valid JSON/Jinja, but a changed effective resource.
    refs = Catalog(resources).references()
    error_code("version_reused", lambda: verify_evolution(previous, refs))


def test_content_update_and_exact_nonmonotonic_recovery_are_valid(tmp_path):
    manifest = owner(tmp_path)
    old_refs = InstructionSource.from_path(tmp_path).references()
    old = create_lock(CONSUMER, old_refs)
    (tmp_path / "skills/evolve/SKILL.md").write_text("Changed instruction.\n", encoding="utf-8")
    manifest["instructions"][0]["version"] = "1.0.1"
    write_manifest(tmp_path, manifest)
    new_refs = InstructionSource.from_path(tmp_path).references()
    updated = create_lock(CONSUMER, new_refs, previous=old)
    report = verify_evolution(old, new_refs)
    assert report["valid"] and not report["review_required"]
    assert report["changes"]["changed"][0]["id"] == "cerejo.evolve"
    assert verify_evolution(updated, old_refs)["valid"]
    assert verify_lock(old, old_refs)["valid"]


def test_contract_update_requires_contract_version_and_preserves_candidate_gate(tmp_path):
    manifest = owner(tmp_path)
    old_refs = InstructionSource.from_path(tmp_path).references()
    previous = create_lock(CONSUMER, old_refs)
    manifest["instructions"][0]["version"] = "2.0.0"
    manifest["instructions"][0]["contract"]["tools"] = "new authority"
    write_manifest(tmp_path, manifest)
    refs = InstructionSource.from_path(tmp_path).references()
    error_code("contract_version_reused", lambda: verify_evolution(previous, refs))
    manifest["instructions"][0]["contract_version"] = "2"
    write_manifest(tmp_path, manifest)
    refs = InstructionSource.from_path(tmp_path).references()
    report = verify_evolution(previous, refs)
    assert report["valid"] and report["review_required"] and not report["consumer_accepted"]
    assert report["review"]["changed"] == [{
        "id": "cerejo.evolve", "fields": ["contract_sha256", "contract_version"]}]
    error_code("contract_changed", lambda: create_lock(CONSUMER, refs, previous=previous))
    updated = create_lock(CONSUMER, refs, previous=previous, allow_contract_change=True)
    assert verify_evolution(updated, old_refs)["valid"]


def test_origin_and_kind_updates_are_reported_and_keep_explicit_candidate_gate(tmp_path):
    manifest = owner(tmp_path)
    previous = create_lock(CONSUMER, InstructionSource.from_path(tmp_path).references())
    for item in manifest["instructions"]:
        item["version"] = "2.0.0"
    manifest["instructions"][0]["kind"] = "agent_guidance"
    manifest["source"]["repository"] = "https://github.com/example/new-owner"
    write_manifest(tmp_path, manifest)
    refs = InstructionSource.from_path(tmp_path).references()
    report = verify_evolution(previous, refs)
    assert report["review"]["changed"] == [
        {"id": "cerejo.evolve", "fields": ["kind", "origin"]},
        {"id": "cerejo.policy", "fields": ["origin"]}]
    error_code("origin_changed", lambda: create_lock(CONSUMER, refs, previous=previous))
    error_code("contract_changed", lambda: create_lock(CONSUMER, refs, previous=previous,
                                                       allow_origin_change=True))
    assert create_lock(CONSUMER, refs, previous=previous, allow_origin_change=True,
                       allow_contract_change=True)


def test_added_and_removed_instructions_are_reported_without_adoption():
    refs = Catalog().references()
    previous = create_lock(CONSUMER, refs[:2])
    report = verify_evolution(previous, refs[1:3])
    assert report["changes"]["added"] == [refs[2]["id"]]
    assert report["changes"]["removed"] == [refs[0]["id"]]
    assert report["review_required"]
    assert report["review"]["removed"] == [refs[0]["id"]]
    assert not report["consumer_accepted"]


def test_only_line_endings_are_normalized(tmp_path):
    owner(tmp_path)
    previous = create_lock(CONSUMER, InstructionSource.from_path(tmp_path).references())
    path = tmp_path / "references/policy.md"
    path.write_bytes(path.read_text(encoding="utf-8").replace("\n", "\r\n").encode("utf-8"))
    assert verify_evolution(previous, InstructionSource.from_path(tmp_path).references())["valid"]
    path.write_bytes(path.read_bytes() + b" ")
    error_code("version_reused", lambda: verify_evolution(previous, InstructionSource.from_path(tmp_path).references()))


@pytest.mark.parametrize("mutation,code", [
    (lambda value: value.update(schema_version=True), "invalid_lock"),
    (lambda value: value["instructions"].append(value["instructions"][0]), "duplicate_instruction"),
    (lambda value: value["instructions"][0].update(content_sha256="0" * 64), "invalid_lock"),
])
def test_malformed_baselines_are_rejected(mutation, code):
    refs = Catalog().references()
    previous = create_lock(CONSUMER, refs)
    mutation(previous)
    error_code(code, lambda: verify_evolution(previous, refs))


def test_wrong_consumer_and_malformed_candidate_are_rejected():
    refs = Catalog().references()
    previous = create_lock(CONSUMER, refs)
    error_code("consumer_mismatch", lambda: verify_evolution(previous, refs, consumer="another"))
    error_code("duplicate_instruction", lambda: verify_evolution(previous, refs + refs[:1]))
    refs[0]["content_sha256"] = "0" * 64
    error_code("invalid_lock", lambda: verify_evolution(previous, refs))


def test_cli_requires_explicit_baseline_and_never_writes_files(tmp_path, capsys):
    owner(tmp_path)
    previous = create_lock(CONSUMER, InstructionSource.from_path(tmp_path).references())
    baseline = tmp_path / "accepted.lock.json"
    baseline.write_text(json.dumps(previous), encoding="utf-8")
    before = {path.relative_to(tmp_path): path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}
    with pytest.raises(SystemExit) as exc:
        main(["verify-evolution", "--source", str(tmp_path), "--consumer", CONSUMER])
    assert exc.value.code == 2
    capsys.readouterr()
    assert main(["verify-evolution", str(baseline), "--source", str(tmp_path),
                 "--consumer", CONSUMER]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["valid"] and not report["consumer_accepted"]
    assert main(["verify-evolution", str(tmp_path / "missing.lock.json"), "--source", str(tmp_path),
                 "--consumer", CONSUMER]) == 2
    assert "file_unavailable" in capsys.readouterr().err
    assert {path.relative_to(tmp_path): path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()} == before


def test_cli_catalog_selection_and_changed_source_failure(tmp_path, capsys):
    refs = Catalog().references(["translate_text"])
    baseline = tmp_path / "accepted.lock.json"
    baseline.write_text(json.dumps(create_lock(CONSUMER, refs)), encoding="utf-8")
    assert main(["verify-evolution", str(baseline), "--instruction", "translate_text",
                 "--consumer", CONSUMER]) == 0
    assert not json.loads(capsys.readouterr().out)["changes"]["removed"]
    manifest = owner(tmp_path)
    previous = create_lock(CONSUMER, InstructionSource.from_path(tmp_path).references())
    baseline.write_text(json.dumps(previous), encoding="utf-8")
    (tmp_path / manifest["instructions"][0]["entrypoint"]).write_text("Unversioned change.\n", encoding="utf-8")
    assert main(["verify-evolution", str(baseline), "--source", str(tmp_path),
                 "--consumer", CONSUMER]) == 2
    assert "version_reused" in capsys.readouterr().err


def test_cli_explicit_template_catalog(tmp_path, capsys):
    catalog = Catalog()
    for name, content in catalog._resources.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    baseline = tmp_path / "accepted.lock.json"
    baseline.write_text(json.dumps(create_lock(CONSUMER, catalog.references())), encoding="utf-8")
    assert main(["verify-evolution", str(baseline), "--catalog", str(tmp_path),
                 "--consumer", CONSUMER]) == 0
    assert json.loads(capsys.readouterr().out)["valid"]
