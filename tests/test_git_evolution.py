from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

from instruction_catalog import Catalog, InstructionSource, create_lock
from instruction_catalog.git_evolution import verify_git_evolution
from test_sources import error_code, owner


CONSUMER = "git-evolution-test"


def git(root, *args, data=None):
    environment = dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")
    result = subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false",
                             "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                             "-C", str(root), *args], input=data, capture_output=True,
                            check=True, env=environment)
    return result.stdout.decode("utf-8").strip()


def commit(root):
    git(root, "add", "--all")
    git(root, "commit", "-m", "Fixture snapshot")
    return git(root, "rev-parse", "HEAD")


def write_manifest(root, manifest):
    (root / "instructions.json").write_text(json.dumps(manifest), encoding="utf-8")


def write_lock(root, *, consumer=CONSUMER):
    lock = create_lock(consumer, InstructionSource.from_path(root).references())
    (root / "consumer.lock.json").write_text(json.dumps(lock), encoding="utf-8")
    return lock


@pytest.fixture
def repository(tmp_path):
    if shutil.which("git") is None:
        pytest.skip("Git is required for the opt-in Git evolution helper")
    root = tmp_path / "repository"
    root.mkdir()
    git(root, "init")
    manifest = owner(root)
    write_lock(root)
    base = commit(root)
    return root, manifest, base


def verify(root, base, **kwargs):
    return verify_git_evolution(root, base, consumer=CONSUMER, source=".", **kwargs)


def test_git_baseline_detects_same_version_after_candidate_relock(repository):
    root, manifest, base = repository
    (root / manifest["instructions"][0]["entrypoint"]).write_text("Changed content.\n", encoding="utf-8")
    write_lock(root)
    before = {path.relative_to(root): path.read_bytes() for path in root.rglob("*")
              if path.is_file() and ".git" not in path.parts}
    error_code("version_reused", lambda: verify(root, base, lock="consumer.lock.json"))
    assert {path.relative_to(root): path.read_bytes() for path in root.rglob("*")
            if path.is_file() and ".git" not in path.parts} == before


def test_valid_bump_and_exact_recovery_use_only_declared_data(repository):
    root, manifest, base = repository
    old_manifest = deepcopy(manifest)
    path = root / manifest["instructions"][0]["entrypoint"]
    old_text = path.read_bytes()
    # This file belongs to the accepted tree but must never be executed.
    (root / "setup.py").write_text("raise RuntimeError('do not execute accepted code')\n", encoding="utf-8")
    base = commit(root)
    path.write_text("Updated content.\n", encoding="utf-8")
    manifest["instructions"][0]["version"] = "2.0.0"
    write_manifest(root, manifest)
    write_lock(root)
    report = verify(root, base, lock="consumer.lock.json")
    assert report["valid"] and report["base_revision"] == base
    assert report["changes"]["changed"][0]["id"] == "cerejo.evolve"
    assert not report["consumer_accepted"] and "candidate_revision" not in report
    updated = commit(root)
    path.write_bytes(old_text)
    write_manifest(root, old_manifest)
    write_lock(root)
    assert verify(root, updated, lock="consumer.lock.json")["valid"]


def test_line_endings_and_set_changes_are_preserved(repository):
    root, manifest, base = repository
    path = root / manifest["instructions"][0]["entrypoint"]
    path.write_bytes(path.read_text(encoding="utf-8").replace("\n", "\r\n").encode("utf-8"))
    assert verify(root, base)["changes"]["changed"] == []
    removed = manifest["instructions"].pop()
    added = deepcopy(removed)
    added["id"] = "new.policy"
    manifest["instructions"].append(added)
    write_manifest(root, manifest)
    write_lock(root)
    report = verify(root, base, lock="consumer.lock.json")
    assert report["changes"]["added"] == ["new.policy"]
    assert report["changes"]["removed"] == ["cerejo.policy"]
    assert report["review_required"]


@pytest.mark.parametrize("revision", ["HEAD", "main", "1234567", "../main", "-" * 40, "a" * 41])
def test_baseline_requires_complete_object_id(repository, revision):
    root, _, _ = repository
    error_code("invalid_revision", lambda: verify(root, revision))


def test_missing_commit_and_noncommit_are_rejected(repository):
    root, _, _ = repository
    error_code("baseline_unavailable", lambda: verify(root, "0" * 40))
    tree = git(root, "rev-parse", "HEAD^{tree}")
    error_code("invalid_revision", lambda: verify(root, tree))


def test_replacement_refs_cannot_substitute_the_accepted_commit(repository):
    root, manifest, base = repository
    (root / manifest["instructions"][0]["entrypoint"]).write_text("Reassigned version.\n", encoding="utf-8")
    write_lock(root)
    replacement = commit(root)
    git(root, "replace", base, replacement)
    error_code("version_reused", lambda: verify(root, base, lock="consumer.lock.json"))


def test_full_sha256_commit_ids_are_supported(tmp_path):
    if shutil.which("git") is None:
        pytest.skip("Git is required for the opt-in Git evolution helper")
    root = tmp_path / "sha256-repository"
    root.mkdir()
    try:
        git(root, "init", "--object-format=sha256")
    except subprocess.CalledProcessError:
        pytest.skip("Installed Git does not support SHA-256 repositories")
    owner(root)
    write_lock(root)
    base = commit(root)
    assert len(base) == 64
    assert verify(root, base, lock="consumer.lock.json")["valid"]


@pytest.mark.parametrize("missing", ["instructions.json", "skills/evolve/SKILL.md", "consumer.lock.json"])
def test_baseline_has_no_fallback_for_missing_declaration_resource_or_lock(repository, missing):
    root, _, _ = repository
    original = (root / missing).read_bytes()
    git(root, "rm", "--cached", "--", missing)
    git(root, "commit", "-m", "Accepted tree lacks required data")
    base = git(root, "rev-parse", "HEAD")
    assert (root / missing).read_bytes() == original
    error_code("baseline_unavailable", lambda: verify(root, base, lock="consumer.lock.json"))


@pytest.mark.parametrize("side", ["accepted", "candidate"])
@pytest.mark.parametrize("change,code", [("resource", "instruction_drift"), ("consumer", "consumer_mismatch"),
                                         ("subset", "instruction_drift")])
def test_both_full_snapshot_locks_are_verified(repository, side, change, code):
    root, _, base = repository
    path = root / "consumer.lock.json"
    original = path.read_text(encoding="utf-8")
    lock = json.loads(original)
    if change == "resource":
        from instruction_catalog.sources import digest
        lock["instructions"][0]["resources"]["skills/evolve/SKILL.md"] = "0" * 64
        lock["instructions"][0]["content_sha256"] = digest(lock["instructions"][0]["resources"])
    elif change == "consumer":
        lock["consumer"] = "another-consumer"
    else:
        lock["instructions"].pop()
    path.write_text(json.dumps(lock), encoding="utf-8")
    if side == "accepted":
        base = commit(root)
        path.write_text(original, encoding="utf-8")
    error_code(code, lambda: verify(root, base, lock="consumer.lock.json"))


def test_baseline_symlink_blob_is_rejected_without_host_symlink_privileges(repository):
    root, _, _ = repository
    oid = git(root, "hash-object", "-w", "--stdin", data=b"../../outside.md")
    git(root, "update-index", "--cacheinfo", f"120000,{oid},skills/evolve/SKILL.md")
    git(root, "commit", "-m", "Accepted symlink fixture")
    base = git(root, "rev-parse", "HEAD")
    error_code("invalid_path", lambda: verify(root, base))


@pytest.mark.parametrize("side", ["accepted", "candidate"])
def test_traversal_is_rejected_before_resource_read(repository, side):
    root, manifest, base = repository
    original = deepcopy(manifest)
    manifest["instructions"][0]["entrypoint"] = "../outside.md"
    write_manifest(root, manifest)
    if side == "accepted":
        base = commit(root)
        write_manifest(root, original)
    error_code("invalid_source", lambda: verify(root, base))


@pytest.mark.parametrize("side", ["accepted", "candidate"])
@pytest.mark.parametrize("content", [b"\xff", b"x" * (2 * 1024 * 1024 + 1)], ids=["invalid-utf8", "oversized"])
def test_invalid_utf8_and_oversized_text_are_rejected(repository, side, content):
    root, manifest, base = repository
    path = root / manifest["instructions"][0]["entrypoint"]
    original = path.read_bytes()
    path.write_bytes(content)
    if side == "accepted":
        base = commit(root)
        path.write_bytes(original)
    error_code("invalid_source", lambda: verify(root, base))


@pytest.mark.parametrize("attribute", ["export-ignore", "export-subst"])
def test_git_blobs_preserve_accepted_content_despite_archive_attributes(repository, attribute):
    root, _, _ = repository
    path = root / "skills/evolve/SKILL.md"
    path.write_text("Accepted $Format:%H$ text.\n", encoding="utf-8")
    (root / ".gitattributes").write_text(f"skills/evolve/SKILL.md {attribute}\n", encoding="utf-8")
    write_lock(root)
    base = commit(root)
    assert verify(root, base, lock="consumer.lock.json")["changes"]["changed"] == []


def test_local_autocrlf_configuration_does_not_transform_accepted_blobs(repository):
    root, manifest, _ = repository
    path = root / manifest["instructions"][0]["entrypoint"]
    path.write_bytes(path.read_text(encoding="utf-8").encode("utf-8"))
    write_lock(root)
    base = commit(root)
    git(root, "config", "core.autocrlf", "true")
    git(root, "config", "core.eol", "crlf")
    assert verify(root, base, lock="consumer.lock.json")["changes"]["changed"] == []


def test_catalog_git_snapshot_checks_effective_template_and_its_version(repository):
    root, _, _ = repository
    catalog = Catalog()
    for name, text in catalog._resources.items():
        path = root / "data" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    base = commit(root)
    arguments = {"repository": root, "base_revision": base, "consumer": CONSUMER, "catalog": "data"}
    assert verify_git_evolution(**arguments)["valid"]
    path = root / "data/templates/translate_text.md.j2"
    path.write_bytes(path.read_bytes() + b"\nAdditional rule.\n")
    error_code("version_reused", lambda: verify_git_evolution(**arguments))
    path = root / "data/manifests/translate_text.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["instruction_version"] = "0.1.1"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    assert verify_git_evolution(**arguments)["valid"]


def test_source_selection_must_be_explicit_and_inside_repository(repository):
    root, _, base = repository
    error_code("invalid_input", lambda: verify_git_evolution(root, base, consumer=CONSUMER))
    error_code("invalid_input", lambda: verify_git_evolution(root, base, consumer=CONSUMER,
                                                             catalog="data", source="."))
    error_code("invalid_path", lambda: verify_git_evolution(root, base, consumer=CONSUMER,
                                                            source=str(root.parent)))
    error_code("invalid_path", lambda: verify(root, base, lock="../outside.lock.json"))


@pytest.mark.skipif(os.name == "nt", reason="Non-UTF-8 filesystem names require a POSIX host")
def test_unselected_non_utf8_repository_names_do_not_enter_source_snapshot(repository):
    root, _, _ = repository
    (root / os.fsdecode(b"unrelated-\xff.bin")).write_bytes(b"not an instruction")
    base = commit(root)
    assert verify(root, base, lock="consumer.lock.json")["valid"]
