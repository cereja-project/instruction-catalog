"""Explicit file access for authors; no model calls or credential discovery."""

from __future__ import annotations

import argparse
from importlib.resources import files
import json
from pathlib import Path
import re
import sys

from .catalog import Catalog, loads
from .contracts import ExecutionProfile
from .errors import CatalogError
from .sources import (InstructionSource, _ordinary_path, compare_locks, create_lock,
                      verify_evolution, verify_lock)


def read_json(path: str | Path):
    try:
        return loads(Path(path).read_text(encoding="utf-8-sig"))
    except OSError:
        raise CatalogError("file_unavailable", "An explicitly supplied JSON file cannot be read.") from None


def new_instruction(root: Path, identifier: str) -> dict:
    if identifier == "base" or not re.fullmatch(r"[a-z][a-z0-9_]*", identifier):
        raise CatalogError("invalid_identifier", "Use a lowercase instruction identifier with letters, digits, or underscores.")
    # The creator writes only a deterministic draft and never overwrites a file.
    if root.is_symlink() or any(parent.is_symlink() for parent in root.parents):
        raise CatalogError("invalid_path", "Authoring destination must not traverse symlinks.")
    data = files("instruction_catalog").joinpath("data")
    destinations = ["catalog.json", "templates/base.md.j2", "blocks/fidelity.md.j2",
                    "blocks/input_data.md.j2", f"manifests/{identifier}.json",
                    f"cases/{identifier}.json", f"templates/{identifier}.md.j2"]
    if len(set(destinations)) != len(destinations):
        raise CatalogError("invalid_identifier", "Instruction destinations must be distinct.")
    resources = {}
    for name in ("catalog.json", "templates/base.md.j2", "blocks/fidelity.md.j2", "blocks/input_data.md.j2"):
        target = root / name
        if not target.exists():
            resources[name] = data.joinpath(name).read_text(encoding="utf-8")
    manifest = {
        "schema_version": 1, "id": identifier, "title": identifier.replace("_", " ").title(),
        "description": "TODO: specify the observable purpose and non-goals.", "status": "draft",
        "default_profile": "medium",
        "profiles": {"medium": {"description": "TODO: define the default behavior.", "template": f"templates/{identifier}.md.j2"}},
        "dependencies": ["blocks/fidelity.md.j2", "blocks/input_data.md.j2", "templates/base.md.j2"],
        "input_schema": {"type": "object", "additionalProperties": False, "required": ["content", "parameters"],
                         "properties": {"content": {"type": "string", "minLength": 1, "pattern": "\\S"},
                                        "parameters": {"type": "object", "additionalProperties": False, "properties": {}}}},
        "output_contract": {"format": "text", "requirements": ["TODO: define output and insufficient-input behavior."]},
        "cases": f"cases/{identifier}.json", "criteria": ["TODO: define observable acceptance criteria."]
    }
    cases = {"schema_version": 1, "instruction_id": identifier, "review_status": "draft", "cases": [
        {"id": "example", "profile": "medium", "input": {"content": "Synthetic example to replace.", "parameters": {}},
         "assertions": {"contains": [], "not_contains": []},
         "rubric": [{"id": "behavior", "criterion": "TODO: replace with a reviewed observable criterion."}]}]}
    resources[f"manifests/{identifier}.json"] = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    resources[f"cases/{identifier}.json"] = json.dumps(cases, ensure_ascii=False, indent=2) + "\n"
    resources[f"templates/{identifier}.md.j2"] = ('{% extends "templates/base.md.j2" %}\n'
        '{% block task %}\nTODO: define the task using the supplied JSON data.\n{% endblock %}\n')
    for name in resources:
        target = root / name
        if target.exists():
            raise CatalogError("already_exists", "Instruction draft would overwrite existing files.")
        if any(parent.is_symlink() for parent in target.parents):
            raise CatalogError("invalid_path", "Authoring destination must not traverse symlinks.")
    root.mkdir(parents=True, exist_ok=True)
    for name, text in resources.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
    return {"instruction_id": identifier, "status": "draft", "files": sorted(resources),
            "message": "Fill all TODOs and review reference cases before evaluation."}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Author and inspect reusable instructions without calling a model.")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("source", "lock", "verify-lock", "verify-evolution"):
        command = sub.add_parser(name)
        location = command.add_mutually_exclusive_group()
        location.add_argument("--source", type=Path, help="Owner's directory containing instructions.json.")
        location.add_argument("--catalog", type=Path, help="Explicit template catalog; installed catalog by default.")
        command.add_argument("--instruction", action="append", dest="ids", help="Select consumed IDs; repeat for multiple instructions.")
        if name == "lock":
            command.add_argument("--consumer", required=True)
            command.add_argument("--output", type=Path, required=True, help="New candidate file; existing files are never overwritten.")
            command.add_argument("--previous", type=Path)
            command.add_argument("--allow-contract-change", action="store_true")
            command.add_argument("--allow-origin-change", action="store_true")
        if name == "verify-lock":
            command.add_argument("lock_file", type=Path)
            command.add_argument("--consumer", required=True)
        if name == "verify-evolution":
            command.add_argument("previous_file", type=Path, help="Explicit accepted consumer lock.")
            command.add_argument("--consumer", required=True)
    command = sub.add_parser("verify-git-evolution")
    command.add_argument("--repository", type=Path, default=Path("."))
    command.add_argument("--base-revision", required=True, help="Explicit accepted Git commit revision.")
    command.add_argument("--consumer", required=True)
    location = command.add_mutually_exclusive_group(required=True)
    location.add_argument("--catalog", type=Path, help="Repository-relative template catalog directory.")
    location.add_argument("--source", type=Path, help="Repository-relative owner instruction directory.")
    command.add_argument("--lock", type=Path, help="Repository-relative lock to verify in both snapshots.")
    command = sub.add_parser("compare-locks")
    command.add_argument("before", type=Path)
    command.add_argument("after", type=Path)
    for name in ("validate", "preview", "impact", "new", "list", "describe", "evaluate"):
        command = sub.add_parser(name)
        command.add_argument("--catalog", type=Path, help="Explicit authoring data directory; installed catalog by default.", required=name == "new")
        if name in ("preview", "new", "describe", "evaluate"):
            command.add_argument("instruction_id")
        if name == "preview":
            command.add_argument("--input", required=True, help="JSON object with content and parameters.")
            command.add_argument("--profile")
        if name == "impact":
            command.add_argument("paths", nargs="+", help="Changed paths relative to catalog data.")
        if name == "evaluate":
            command.add_argument("--outputs", required=True)
            command.add_argument("--execution-profile", required=True)
            command.add_argument("--review")
    args = parser.parse_args(argv)
    try:
        if args.command in ("source", "lock", "verify-lock", "verify-evolution"):
            source = InstructionSource.from_path(args.source) if args.source else (Catalog.from_path(args.catalog) if args.catalog else Catalog())
            references = source.references(args.ids)
            if args.command == "source":
                result = {"instructions": references, "verification": "declared_identity_and_resources", "model_qualified": False}
            elif args.command == "verify-lock":
                result = verify_lock(read_json(args.lock_file), references, consumer=args.consumer)
            elif args.command == "verify-evolution":
                result = verify_evolution(read_json(args.previous_file), references, consumer=args.consumer)
            else:
                result = create_lock(args.consumer, references,
                                     previous=read_json(args.previous) if args.previous else None,
                                     allow_contract_change=args.allow_contract_change,
                                     allow_origin_change=args.allow_origin_change)
                _ordinary_path(args.output.absolute().parent)
                if args.output.is_symlink():
                    raise CatalogError("invalid_path", "Lock destination must not traverse symlinks.")
                with args.output.open("x", encoding="utf-8", newline="\n") as stream:
                    stream.write(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
        elif args.command == "verify-git-evolution":
            from .git_evolution import verify_git_evolution
            result = verify_git_evolution(args.repository, args.base_revision, consumer=args.consumer,
                                          catalog=args.catalog, source=args.source, lock=args.lock)
        elif args.command == "compare-locks":
            result = compare_locks(read_json(args.before), read_json(args.after))
        elif args.command == "new":
            result = new_instruction(args.catalog, args.instruction_id)
        else:
            catalog = Catalog.from_path(args.catalog) if args.catalog else Catalog()
            if args.command == "list":
                result = catalog.list_instructions()
            elif args.command == "describe":
                result = catalog.describe(args.instruction_id)
            elif args.command == "validate":
                result = {"valid": True, "catalog_version": catalog.version, "validation": "structural",
                          "instructions": len(catalog.list_instructions()), "model_qualified": False,
                          "drafts": [item["id"] for item in catalog.list_instructions() if item["status"] == "draft"]}
            elif args.command == "impact":
                result = {"affected_instructions": catalog.impact(args.paths)}
            elif args.command == "preview":
                value = read_json(args.input)
                if type(value) is not dict or set(value) != {"content", "parameters"}:
                    raise CatalogError("invalid_input", "Input file must contain exactly content and parameters.")
                result = catalog.prepare(args.instruction_id, value["content"], value["parameters"], args.profile).to_dict()
            else:
                from .evaluation import evaluate
                result = evaluate(catalog, args.instruction_id,
                                  ExecutionProfile.from_dict(read_json(args.execution_profile)),
                                  read_json(args.outputs), read_json(args.review) if args.review else None)
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return 0
    except CatalogError as exc:
        print(json.dumps({"error": exc.to_dict()}, ensure_ascii=False), file=sys.stderr)
        return 2
    except (OSError, UnicodeError):
        print(json.dumps({"error": {"code": "file_unavailable", "message": "An explicitly requested file cannot be read or written."}}), file=sys.stderr)
        return 2
