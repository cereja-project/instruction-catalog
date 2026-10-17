from hashlib import sha256
import json

import pytest

from instruction_catalog import (Catalog, CatalogError, InstructionSource, compare_locks,
                                 create_lock, make_result, verify_lock)
from instruction_catalog.cli import main, new_instruction


def owner(tmp_path):
    manifest = {"schema_version": 1,
                "source": {"repository": "https://github.com/cereja-project/cerejo-plugin"},
                "instructions": [
                    {"id": "cerejo.evolve", "version": "1.0.0", "kind": "work_procedure",
                     "entrypoint": "skills/evolve/SKILL.md", "dependencies": ["references/policy.md"],
                     "contract_version": "1", "contract": {"trigger": "component evolution", "tools": "caller-owned"}},
                    {"id": "cerejo.policy", "version": "1.0.0", "kind": "agent_guidance",
                     "entrypoint": "references/policy.md", "dependencies": [],
                     "contract_version": "1", "contract": {"scope": "selective procedure"}}]}
    (tmp_path / "instructions.json").write_text(json.dumps(manifest), encoding="utf-8")
    (tmp_path / "skills/evolve").mkdir(parents=True)
    (tmp_path / "references").mkdir()
    (tmp_path / "skills/evolve/SKILL.md").write_text("Inspect and preserve consumer contracts.\n", encoding="utf-8")
    (tmp_path / "references/policy.md").write_text("Approval remains with the user.\n", encoding="utf-8")
    return manifest


def error_code(code, action):
    with pytest.raises(CatalogError) as error:
        action()
    assert error.value.code == code


def test_catalog_identity_is_effective_and_survives_result():
    from test_evidence_binding import execution
    catalog = Catalog()
    references = catalog.references()
    assert len(references) == 8 and {item["kind"] for item in references} == {"content_transform"}
    locked = create_lock("cereja-project/cerejo", references)
    assert verify_lock(locked, references, consumer="cereja-project/cerejo")["valid"]
    task = catalog.prepare("translate_text", "{{ still input data }}", {"target_language": "English"})
    assert task.provenance["identity"] == catalog.reference("translate_text")
    assert task.provenance["rendered_sha256"] == sha256(task.instruction.encode()).hexdigest()
    result = make_result(task, execution(), text="Result", finish_reason="stop")
    assert result.provenance == task.provenance
    result.provenance["identity"]["version"] = "fake"
    assert result.provenance == task.provenance
    data = dict(catalog._resources)
    data["blocks/fidelity.md.j2"] += "\nPreserve explicit dates.\n"
    error_code("instruction_drift", lambda: verify_lock(locked, Catalog(data).references()))
    error_code("version_reused", lambda: create_lock("cereja-project/cerejo", Catalog(data).references(), previous=locked))


def test_owner_source_snapshot_dependency_drift_and_recovery(tmp_path):
    owner(tmp_path)
    source = InstructionSource.from_path(tmp_path)
    lock = create_lock("cerejo-plugin", source.references())
    original = (tmp_path / "references/policy.md").read_bytes()
    assert verify_lock(lock, source.references())["valid"]
    loaded = source.load("cerejo.evolve", lock=lock)
    assert loaded["identity"]["kind"] == "work_procedure"
    (tmp_path / "references/policy.md").write_text("Changed policy\n", encoding="utf-8")
    changed = InstructionSource.from_path(tmp_path)
    error_code("instruction_drift", lambda: verify_lock(lock, changed.references()))
    # The originally admitted snapshot stays the one actually loaded.
    assert source.load("cerejo.evolve", lock=lock) == loaded
    error_code("instruction_drift", lambda: changed.load("cerejo.evolve", lock=lock))
    (tmp_path / "references/policy.md").write_bytes(original)
    assert verify_lock(lock, InstructionSource.from_path(tmp_path).references())["valid"]


def test_explicit_update_contract_origin_and_version_controls(tmp_path):
    manifest = owner(tmp_path)
    old = create_lock("plugin", InstructionSource.from_path(tmp_path).references())
    resource = tmp_path / "skills/evolve/SKILL.md"
    resource.write_text("Inspect, verify and preserve contracts.\n", encoding="utf-8")
    error_code("version_reused", lambda: create_lock("plugin", InstructionSource.from_path(tmp_path).references(), previous=old))
    manifest["instructions"][0]["version"] = "1.0.1"
    (tmp_path / "instructions.json").write_text(json.dumps(manifest), encoding="utf-8")
    updated = create_lock("plugin", InstructionSource.from_path(tmp_path).references(), previous=old)
    assert compare_locks(old, updated)["changed"][0]["id"] == "cerejo.evolve"
    manifest["instructions"][0]["contract"]["tools"] = "different authority"
    manifest["instructions"][0]["version"] = "2.0.0"
    (tmp_path / "instructions.json").write_text(json.dumps(manifest), encoding="utf-8")
    refs = InstructionSource.from_path(tmp_path).references()
    error_code("contract_version_reused", lambda: create_lock("plugin", refs, previous=updated, allow_contract_change=True))
    manifest["instructions"][0]["contract_version"] = "2"
    (tmp_path / "instructions.json").write_text(json.dumps(manifest), encoding="utf-8")
    refs = InstructionSource.from_path(tmp_path).references()
    error_code("contract_changed", lambda: create_lock("plugin", refs, previous=updated))
    assert create_lock("plugin", refs, previous=updated, allow_contract_change=True)
    refs[0]["origin"]["repository"] = "https://github.com/another/owner"
    error_code("origin_changed", lambda: create_lock("plugin", refs, previous=updated, allow_contract_change=True))


@pytest.mark.parametrize("mutation,code", [
    (lambda value: value.update(consumer="other"), "consumer_mismatch"),
    (lambda value: value["instructions"].append(value["instructions"][0]), "duplicate_instruction"),
    (lambda value: value["instructions"].pop(), "instruction_drift"),
    (lambda value: value["instructions"][0].update(content_sha256="0" * 64), "invalid_lock"),
    (lambda value: value.update(unexpected="secret data"), "invalid_lock"),
])
def test_lock_rejects_changed_consumer_set_duplicates_and_malformed_data(mutation, code):
    refs = Catalog().references()
    lock = create_lock("app", refs)
    mutation(lock)
    error_code(code, lambda: verify_lock(lock, refs, consumer="app"))


@pytest.mark.parametrize("path", ["../outside.md", "/outside.md", "C:/outside.md", "folder/../outside.md", "folder\\outside.md", "."])
def test_owner_rejects_unsafe_resources_before_reading(tmp_path, path):
    manifest = owner(tmp_path)
    manifest["instructions"][0]["entrypoint"] = path
    (tmp_path / "instructions.json").write_text(json.dumps(manifest), encoding="utf-8")
    error_code("invalid_source", lambda: InstructionSource.from_path(tmp_path))


def test_owner_rejects_symlinks(tmp_path):
    owner(tmp_path)
    target = tmp_path / "skills/evolve/SKILL.md"
    outside = tmp_path / "outside.md"
    outside.write_text("external", encoding="utf-8")
    target.unlink()
    try:
        target.symlink_to(outside)
    except OSError:
        pytest.skip("Host cannot create symlinks")
    error_code("invalid_path", lambda: InstructionSource.from_path(tmp_path))


def test_text_identity_normalizes_only_line_endings(tmp_path):
    owner(tmp_path)
    initial = InstructionSource.from_path(tmp_path).references()
    path = tmp_path / "references/policy.md"
    path.write_bytes(path.read_text(encoding="utf-8").replace("\n", "\r\n").encode("utf-8"))
    assert InstructionSource.from_path(tmp_path).references() == initial
    path.write_bytes(path.read_bytes() + b" ")
    assert InstructionSource.from_path(tmp_path).references() != initial


def test_legacy_authoring_has_no_invented_canonical_identity(tmp_path):
    new_instruction(tmp_path, "local_draft")
    catalog = Catalog.from_path(tmp_path)
    assert "identity" not in catalog.prepare("local_draft", "data").provenance
    error_code("unversioned_instruction", lambda: catalog.reference("local_draft"))


def test_cli_lock_update_verify_compare_and_no_overwrite(tmp_path, capsys):
    owner(tmp_path)
    lock = tmp_path / "consumption.lock.json"
    base = ["--source", str(tmp_path)]
    assert main(["lock", *base, "--consumer", "plugin", "--output", str(lock)]) == 0
    capsys.readouterr()
    original = lock.read_bytes()
    assert main(["verify-lock", str(lock), *base, "--consumer", "plugin"]) == 0
    assert json.loads(capsys.readouterr().out)["valid"]
    assert main(["lock", *base, "--consumer", "plugin", "--output", str(lock)]) == 2
    capsys.readouterr()
    assert lock.read_bytes() == original
    assert main(["compare-locks", str(lock), str(lock)]) == 0
    assert json.loads(capsys.readouterr().out)["changed"] == []
    (tmp_path / "references/policy.md").write_text("Drift", encoding="utf-8")
    assert main(["verify-lock", str(lock), *base, "--consumer", "plugin"]) == 2
    assert "instruction_drift" in capsys.readouterr().err


def test_subset_consumption_does_not_adopt_new_instructions():
    catalog = Catalog()
    refs = catalog.references(["translate_text"])
    lock = create_lock("narrow-consumer", refs)
    assert verify_lock(lock, catalog.references(["translate_text"]))["valid"]
    error_code("instruction_drift", lambda: verify_lock(lock, catalog.references()))


def test_owner_rejects_directory_in_place_of_text(tmp_path):
    owner(tmp_path)
    path = tmp_path / "references/policy.md"
    path.unlink()
    path.mkdir()
    error_code("invalid_source", lambda: InstructionSource.from_path(tmp_path))


def test_source_schema_rejects_boolean_revision(tmp_path):
    manifest = owner(tmp_path)
    manifest["schema_version"] = True
    (tmp_path / "instructions.json").write_text(json.dumps(manifest), encoding="utf-8")
    error_code("invalid_source", lambda: InstructionSource.from_path(tmp_path))


def test_owner_rejects_fifo_without_opening_it(tmp_path):
    import os
    if not hasattr(os, "mkfifo"):
        pytest.skip("POSIX FIFO is unavailable on this host")
    owner(tmp_path)
    path = tmp_path / "references/policy.md"
    path.unlink()
    os.mkfifo(path)
    error_code("invalid_source", lambda: InstructionSource.from_path(tmp_path))
