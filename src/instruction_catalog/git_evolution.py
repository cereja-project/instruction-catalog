"""Opt-in comparison with an available Git commit, without executing its code."""

from __future__ import annotations

from hashlib import sha1, sha256
from io import BytesIO
import os
from pathlib import Path
import re
import stat
import subprocess

from .catalog import Catalog, _safe_name, loads
from .errors import CatalogError
from .sources import (InstructionSource, _ordinary_path, _validate, create_lock,
                      verify_evolution, verify_lock)


_MAX_RESOURCE_BYTES = 2 * 1024 * 1024
_MAX_SNAPSHOT_BYTES = 64 * 1024 * 1024
_MAX_RESOURCES = 4096


def _resource_name(name: str) -> bool:
    try:
        name.encode("utf-8")
    except UnicodeError:
        return False
    return _safe_name(name)


def _git(repository: Path, *args: str, data: bytes | None = None) -> bytes:
    environment = dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0",
                       GIT_LITERAL_PATHSPECS="1")
    try:
        result = subprocess.run(["git", "--no-replace-objects", "-C", str(repository), *args],
                                env=environment, input=data, capture_output=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise CatalogError("git_unavailable", "Git is unavailable or did not complete the read-only operation.") from None
    if result.returncode:
        raise CatalogError("baseline_unavailable", "The selected Git repository, commit or resources are unavailable.")
    return result.stdout


def _relative(repository: Path, value: str, *, directory: bool = False) -> str:
    path = Path(value)
    if ".." in path.parts:
        raise CatalogError("invalid_path", "Selected paths must stay inside the repository without parent traversal.")
    path = path if path.is_absolute() else repository / path
    try:
        name = path.absolute().relative_to(repository).as_posix()
    except ValueError:
        raise CatalogError("invalid_path", "Selected paths must stay inside the repository.") from None
    if name == "." and directory:
        return ""
    if not _resource_name(name):
        raise CatalogError("invalid_path", "Selected paths must be ordinary relative repository paths.")
    return name


def _joined(root: str, name: str) -> str:
    return f"{root}/{name}" if root else name


def _decode(content: bytes) -> str:
    if len(content) > _MAX_RESOURCE_BYTES:
        raise CatalogError("invalid_source", "Instruction resources must be at most 2 MiB.")
    try:
        return content.decode("utf-8")
    except UnicodeError:
        raise CatalogError("invalid_source", "Instruction resources must be valid UTF-8 text.") from None


def _bounded(sizes: list[int]) -> None:
    if (len(sizes) > _MAX_RESOURCES or sum(sizes) > _MAX_SNAPSHOT_BYTES
            or any(size > _MAX_RESOURCE_BYTES for size in sizes)):
        raise CatalogError("invalid_source", "Instruction snapshots exceed the supported resource size or count.")


class _GitSnapshot:
    def __init__(self, repository: Path, revision: str):
        self.repository, self.revision = repository, revision
        self.entries: dict[str, tuple[str, str, int]] = {}
        self._sizes: dict[str, int] = {}
        # Recursive listing exposes symlinks/gitlinks but does not follow them.
        for record in _git(repository, "ls-tree", "-r", "-l", "-z", "--full-tree", revision).split(b"\0"):
            if not record:
                continue
            try:
                metadata, raw_name = record.split(b"\t", 1)
                mode, kind, oid, size = metadata.split()
                # Unselected repository files need not have instruction-compatible
                # names. Selected catalog/resource paths are checked separately.
                name = raw_name.decode("utf-8", errors="surrogateescape")
                self.entries[name] = (mode.decode("ascii"), oid.decode("ascii"),
                                      int(size) if kind == b"blob" else -1)
            except (ValueError, UnicodeError):
                raise CatalogError("invalid_path", "Git tree entries must have supported UTF-8 paths and metadata.") from None

    def names(self, root: str) -> list[str]:
        prefix = root + "/" if root else ""
        selected = []
        for name, (mode, _oid, _size) in self.entries.items():
            if name == root or name.startswith(prefix):
                if not _resource_name(name) or mode not in {"100644", "100755"}:
                    raise CatalogError("invalid_path", "Instruction snapshots cannot contain symlinks, gitlinks or unsafe paths.")
                relative = name[len(prefix):]
                if relative.endswith((".json", ".md.j2")):
                    selected.append(relative)
        return selected

    def read(self, names: list[str]) -> dict[str, str]:
        selected = {}
        for name in sorted(set(names)):
            if not _resource_name(name):
                raise CatalogError("invalid_path", "Instruction resource paths must stay inside their declared root.")
            if name not in self.entries:
                raise CatalogError("baseline_unavailable", "A required instruction declaration or resource is absent from the Git commit.")
            mode, oid, size = self.entries[name]
            if mode not in {"100644", "100755"} or size < 0:
                raise CatalogError("invalid_path", "Instruction snapshots require ordinary files, without symlinks or gitlinks.")
            selected[name] = (oid, size)
        self._sizes.update({name: size for name, (_oid, size) in selected.items()})
        _bounded(list(self._sizes.values()))
        if not selected:
            return {}
        # Read exact blobs, bypassing archive/checkout attributes and line-ending
        # conversion. Object IDs travel through stdin, not command-line paths.
        requests = b"".join(f"{oid}\n".encode("ascii") for oid, _size in selected.values())
        stream = BytesIO(_git(self.repository, "cat-file", "--batch", data=requests))
        result = {}
        for name, (oid, size) in selected.items():
            if stream.readline(256) != f"{oid} blob {size}\n".encode("ascii"):
                raise CatalogError("baseline_unavailable", "A required Git blob is unavailable or has changed metadata.")
            content = stream.read(size)
            if len(content) != size or stream.read(1) != b"\n":
                raise CatalogError("baseline_unavailable", "Git returned an incomplete instruction blob.")
            hasher = sha1 if len(oid) == 40 else sha256
            if hasher(f"blob {len(content)}\0".encode("ascii") + content).hexdigest() != oid:
                raise CatalogError("baseline_unavailable", "A Git instruction blob does not match its object ID.")
            result[name] = _decode(content)
        if stream.read(1):
            raise CatalogError("baseline_unavailable", "Git returned unexpected instruction blob data.")
        return result


class _WorkingSnapshot:
    def __init__(self, repository: Path):
        self.repository = repository
        self._sizes: dict[str, int] = {}

    def names(self, root: str) -> list[str]:
        directory = self.repository / root
        _ordinary_path(directory)
        if not directory.is_dir():
            raise CatalogError("source_unavailable", "The selected catalog directory is unavailable.")
        result = []
        try:
            for parent, directories, files in os.walk(directory, followlinks=False):
                for name in directories + files:
                    path = Path(parent) / name
                    _ordinary_path(path)
                    if name in files:
                        if not stat.S_ISREG(path.lstat().st_mode):
                            raise CatalogError("invalid_path", "Instruction snapshots require ordinary files.")
                        if name.endswith((".json", ".md.j2")):
                            result.append(path.relative_to(directory).as_posix())
        except OSError:
            raise CatalogError("source_unavailable", "The selected catalog resources are unavailable.") from None
        return sorted(result)

    def read(self, names: list[str]) -> dict[str, str]:
        result = {}
        try:
            for name in sorted(set(names)):
                if not _resource_name(name):
                    raise CatalogError("invalid_path", "Instruction resource paths must stay inside their declared root.")
                path = self.repository / name
                _ordinary_path(path)
                info = path.stat()
                if not stat.S_ISREG(info.st_mode):
                    raise CatalogError("invalid_path", "Instruction resources must be ordinary files.")
                self._sizes[name] = info.st_size
                _bounded(list(self._sizes.values()))
                with path.open("rb") as stream:
                    result[name] = _decode(stream.read(_MAX_RESOURCE_BYTES + 1))
        except OSError:
            raise CatalogError("source_unavailable", "A selected instruction declaration or resource is unavailable.") from None
        return result


def _references(snapshot, *, catalog: str | None, source: str | None) -> list[dict]:
    if catalog is not None:
        names = snapshot.names(catalog)
        data = snapshot.read([_joined(catalog, name) for name in names])
        return Catalog({name: data[_joined(catalog, name)] for name in names}).references()
    manifest_path = _joined(source, "instructions.json")
    manifest = loads(snapshot.read([manifest_path])[manifest_path])
    _validate("instruction-source.schema.json", manifest)
    names = sorted({path for item in manifest["instructions"] for path in
                    [item["entrypoint"], *item["dependencies"]]})
    data = snapshot.read([_joined(source, name) for name in names])
    return InstructionSource(manifest, {name: data[_joined(source, name)] for name in names}).references()


def verify_git_evolution(repository: Path | str, base_revision: str, *, consumer: str,
                         catalog: str | None = None, source: str | None = None,
                         lock: str | None = None) -> dict:
    """Check current files against one exact available commit, without fetching.

    Git is needed only for this helper. The accepted revision supplies data, never
    Python, schemas or scripts to execute. Both explicit locks must match their
    full source snapshots. Working files may be dirty; no candidate SHA is claimed.
    """
    if (catalog is None) == (source is None):
        raise CatalogError("invalid_input", "Select exactly one explicit catalog or instruction source.")
    if type(base_revision) is not str or not re.fullmatch(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})", base_revision):
        raise CatalogError("invalid_revision", "The accepted revision must be a complete Git commit object ID.")
    repository = Path(repository).absolute()
    _ordinary_path(repository)
    try:
        top = Path(_git(repository, "rev-parse", "--show-toplevel").decode("utf-8").strip()).absolute()
    except UnicodeError:
        raise CatalogError("invalid_path", "The repository root must use a supported UTF-8 path.") from None
    if top != repository:
        raise CatalogError("invalid_path", "Select the repository root explicitly.")
    if _git(repository, "cat-file", "-t", base_revision).strip() != b"commit":
        raise CatalogError("invalid_revision", "The accepted object must be a Git commit.")
    catalog = _relative(repository, catalog, directory=True) if catalog is not None else None
    source = _relative(repository, source, directory=True) if source is not None else None
    lock = _relative(repository, lock) if lock is not None else None
    accepted, candidate = _GitSnapshot(repository, base_revision), _WorkingSnapshot(repository)
    before = _references(accepted, catalog=catalog, source=source)
    after = _references(candidate, catalog=catalog, source=source)
    if lock is not None:
        previous = loads(accepted.read([lock])[lock])
        current = loads(candidate.read([lock])[lock])
        verify_lock(previous, before, consumer=consumer)
        verify_lock(current, after, consumer=consumer)
    else:
        previous = create_lock(consumer, before)
    return {**verify_evolution(previous, after, consumer=consumer), "base_revision": base_revision.lower()}
