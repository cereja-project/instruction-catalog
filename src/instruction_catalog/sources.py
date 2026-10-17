"""Canonical text sources and explicit consumer locks, without fetching or execution."""

from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
from importlib.resources import files
import json
from pathlib import Path
import stat

from jsonschema import Draft202012Validator

from .contracts import json_data
from .errors import CatalogError


def digest(value: dict) -> str:
    """Identity serialization v1: finite JSON, sorted keys, ASCII UTF-8, compact."""
    return sha256(json.dumps(json_data(value), sort_keys=True, ensure_ascii=True,
                             separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def _validate(name: str, value: dict) -> None:
    schema = json.loads(files("instruction_catalog").joinpath(name).read_text(encoding="utf-8"))
    if next(Draft202012Validator(schema).iter_errors(json_data(value)), None):
        raise CatalogError("invalid_source" if name == "instruction-source.schema.json" else "invalid_lock",
                           "Instruction source or consumer lock violates its schema.")


def make_reference(*, identifier: str, version: str, kind: str, origin: dict,
                   contract_version: str, contract: dict, resources: dict[str, str]) -> dict:
    """Bind the declared contract and every effective text resource to one identity.

    Text is UTF-8 with universal newlines normalized to LF. No whitespace stripping,
    Unicode normalization, rendering, model execution or semantic approval occurs.
    """
    hashes = {path: sha256(content.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")).hexdigest()
              for path, content in sorted(resources.items())}
    result = {"id": identifier, "version": version, "kind": kind, "origin": deepcopy(origin),
              "contract_version": contract_version, "contract_sha256": digest(contract),
              "content_sha256": digest(hashes), "resources": hashes}
    _validate("consumer-lock.schema.json", {"schema_version": 1, "consumer": "validation", "instructions": [result]})
    return result


def _references(values: list[dict]) -> dict[str, dict]:
    _validate("consumer-lock.schema.json", {"schema_version": 1, "consumer": "validation", "instructions": values})
    result = {}
    for item in values:
        if item["id"] in result:
            raise CatalogError("duplicate_instruction", "Consumed instruction IDs must be unique across origins.")
        if item["content_sha256"] != digest(item["resources"]):
            raise CatalogError("invalid_lock", "Instruction resource digest does not match the declared content digest.")
        result[item["id"]] = deepcopy(item)
    return result


def create_lock(consumer: str, references: list[dict], *, previous: dict | None = None,
                allow_contract_change: bool = False, allow_origin_change: bool = False) -> dict:
    """Create a reviewable candidate. Never update files, download, or adopt it.

    An existing version cannot be reassigned to changed resources/contract/origin.
    Breaking contract, category or ownership changes require explicit acknowledgement.
    """
    current = _references(references)
    result = {"schema_version": 1, "consumer": consumer,
              "instructions": [current[key] for key in sorted(current)]}
    _validate("consumer-lock.schema.json", result)
    if previous is not None:
        _validate("consumer-lock.schema.json", previous)
        if previous["consumer"] != consumer:
            raise CatalogError("consumer_mismatch", "Previous lock belongs to a different consumer.")
        old = _references(previous["instructions"])
        for key in old.keys() & current.keys():
            before, after = old[key], current[key]
            if before == after:
                continue
            if before["version"] == after["version"]:
                raise CatalogError("version_reused", "Changed instructions require a distinct instruction version.")
            if before["contract_sha256"] != after["contract_sha256"] and before["contract_version"] == after["contract_version"]:
                raise CatalogError("contract_version_reused", "Changed contracts require a distinct contract version.")
            if before["origin"] != after["origin"] and not allow_origin_change:
                raise CatalogError("origin_changed", "Changing canonical ownership requires explicit acknowledgement.")
            if any(before[field] != after[field] for field in ("kind", "contract_version", "contract_sha256")) and not allow_contract_change:
                raise CatalogError("contract_changed", "Changing instruction contracts requires explicit acknowledgement and consumer verification.")
    return result


def verify_lock(lock: dict, references: list[dict], *, consumer: str | None = None) -> dict:
    """Require exact identities for the consumer-selected set, with no fallback."""
    _validate("consumer-lock.schema.json", lock)
    if consumer is not None and lock["consumer"] != consumer:
        raise CatalogError("consumer_mismatch", "Lock belongs to a different consumer.")
    expected, actual = _references(lock["instructions"]), _references(references)
    if expected != actual:
        raise CatalogError("instruction_drift", "Consumed instruction identity, contract or resources differ from the lock.")
    return {"valid": True, "consumer": lock["consumer"], "instructions": len(expected),
            "lock_sha256": digest(lock), "verification": "identity_and_resources", "model_qualified": False}


def compare_locks(before: dict, after: dict) -> dict:
    """Report candidate differences, preserving both inputs."""
    for value in (before, after):
        _validate("consumer-lock.schema.json", value)
    if before["consumer"] != after["consumer"]:
        raise CatalogError("consumer_mismatch", "Locks belong to different consumers.")
    old, new = _references(before["instructions"]), _references(after["instructions"])
    return {"consumer": before["consumer"], "added": sorted(new.keys() - old.keys()),
            "removed": sorted(old.keys() - new.keys()),
            "changed": [{"id": key, "fields": sorted(field for field in old[key] if old[key][field] != new[key][field])}
                        for key in sorted(old.keys() & new.keys()) if old[key] != new[key]]}


def verify_evolution(previous: dict, references: list[dict], *, consumer: str | None = None) -> dict:
    """Check version integrity against one accepted snapshot, without adopting it.

    Correctly versioned ownership/contract changes are reported for review. Their
    technical comparison does not acknowledge them for candidate creation, approve
    a consumer update, or check versions absent from the supplied previous lock.
    Exact recovery to an older version remains possible; ordering is not enforced.
    """
    _validate("consumer-lock.schema.json", previous)
    selected_consumer = previous["consumer"] if consumer is None else consumer
    candidate = create_lock(selected_consumer, references, previous=previous,
                            allow_contract_change=True, allow_origin_change=True)
    changes = compare_locks(previous, candidate)
    review_fields = {"origin", "kind", "contract_version", "contract_sha256"}
    review = {"removed": changes["removed"], "changed": [
        {"id": item["id"], "fields": fields}
        for item in changes["changed"]
        if (fields := [field for field in item["fields"] if field in review_fields])]}
    return {"valid": True, "consumer": selected_consumer, "verification": "instruction_evolution",
            "model_qualified": False, "consumer_accepted": False, "changes": changes,
            "review_required": bool(review["removed"] or review["changed"]), "review": review}


def _ordinary_path(path: Path) -> None:
    for item in (path, *path.parents):
        try:
            info = item.lstat()
        except OSError:
            raise CatalogError("source_unavailable", "An explicitly selected instruction source is unavailable.") from None
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise CatalogError("invalid_path", "Instruction sources must not traverse symlinks or reparse points.")


def _read_text(path: Path) -> str:
    _ordinary_path(path)
    if not path.is_file() or path.stat().st_size > 2 * 1024 * 1024:
        raise CatalogError("invalid_source", "Instruction resources must be ordinary UTF-8 files of at most 2 MiB.")
    return path.read_text(encoding="utf-8")


class InstructionSource:
    """Snapshot of an owner's declared instructions. The owner retains its files."""

    def __init__(self, manifest: dict, resources: dict[str, str]):
        _validate("instruction-source.schema.json", manifest)
        self._manifest = deepcopy(manifest)
        self._resources = dict(resources)
        self._items = {}
        for item in manifest["instructions"]:
            key = item["id"]
            if key in self._items:
                raise CatalogError("duplicate_instruction", "Instruction IDs must be unique within a source.")
            paths = [item["entrypoint"], *item["dependencies"]]
            if len(set(paths)) != len(paths):
                raise CatalogError("invalid_source", "Instruction resources must be distinct.")
            if any(path not in resources or type(resources[path]) is not str for path in paths):
                raise CatalogError("missing_resource", "A declared instruction resource is missing.")
            self._items[key] = make_reference(
                identifier=key, version=item["version"], kind=item["kind"],
                origin={"repository": manifest["source"]["repository"], "path": item["entrypoint"]},
                contract_version=item["contract_version"], contract=item["contract"],
                resources={path: resources[path] for path in paths})

    @classmethod
    def from_path(cls, root: str | Path) -> InstructionSource:
        from .catalog import loads
        root = Path(root).absolute()
        _ordinary_path(root)
        if not root.is_dir():
            raise CatalogError("invalid_source", "Instruction source root must be a directory.")
        manifest_path = root / "instructions.json"
        try:
            manifest = loads(_read_text(manifest_path))
            _validate("instruction-source.schema.json", manifest)
            resources = {}
            for item in manifest["instructions"]:
                for name in [item["entrypoint"], *item["dependencies"]]:
                    path = root / name
                    if name not in resources:
                        resources[name] = _read_text(path)
            return cls(manifest, resources)
        except (OSError, UnicodeError):
            raise CatalogError("source_unavailable", "Declared instruction text cannot be read as UTF-8.") from None

    def reference(self, instruction_id: str) -> dict:
        if type(instruction_id) is not str or instruction_id not in self._items:
            raise CatalogError("unknown_instruction", "Instruction is not declared by this source.")
        return deepcopy(self._items[instruction_id])

    def references(self, ids: list[str] | None = None) -> list[dict]:
        return [self.reference(key) for key in (sorted(self._items) if ids is None else ids)]

    def load(self, instruction_id: str, *, lock: dict | None = None) -> dict:
        """Return guidance as text/data. Loading does not execute a procedure."""
        identity = self.reference(instruction_id)
        if lock is not None:
            _validate("consumer-lock.schema.json", lock)
            verify_lock(lock, self.references([item["id"] for item in lock["instructions"]]))
            if instruction_id not in {item["id"] for item in lock["instructions"]}:
                raise CatalogError("undeclared_instruction", "Instruction is not declared by this consumer.")
        return {"text": self._resources[identity["origin"]["path"]], "identity": identity}
