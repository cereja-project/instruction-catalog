"""Validate textual JSON proposals using closed, pure, versioned invariants."""
from __future__ import annotations

from pathlib import PurePosixPath
import re

from jsonschema import Draft202012Validator, SchemaError

from .catalog import _local_schema, _safe_name, _validate_json, loads
from .contracts import PreparedTask
from .errors import CatalogError


def _require(condition: bool) -> None:
    if not condition:
        raise CatalogError("invalid_output", "Structured output violates its declared invariants.")


def _guided_task(value: dict) -> None:
    _require(bool(value["understanding"].strip()) and bool(value["proposed_brief"].strip()))
    questions = value["questions"]
    ids = [question["id"] for question in questions]
    _require(len(ids) == len(set(ids)))
    _require(not value["ready_for_review"] or not questions)


def _file_map(value: dict) -> None:
    names = {name.casefold() for name in value}
    _require(len(names) == len(value))
    for name in value:
        _require(_safe_name(name))
        path = PurePosixPath(name)
        _require(all(part.casefold() != ".git" and not part.endswith((".", " "))
                     and not re.fullmatch(r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", part)
                     and not any(ord(char) < 32 or char in '<>"|?*' for char in part)
                     for part in path.parts))
        _require(not any(str(parent).casefold() in names for parent in path.parents if str(parent) != "."))


def _task_proposal(value: dict) -> None:
    requirements = value["requirements"]
    requirement_ids = {item["id"] for item in requirements}
    _require(len(requirement_ids) == len(requirements))
    criteria = value["acceptance_criteria"]
    criterion_ids = {item["id"] for item in criteria}
    _require(len(criterion_ids) == len(criteria))
    covered = set()
    for criterion in criteria:
        refs = set(criterion["requirement_ids"])
        _require(refs <= requirement_ids)
        covered.update(refs)
    _require(covered == requirement_ids)
    _require(any(item["method"] == "automated" for item in criteria))
    covered = set()
    for step in value["validation_plan"]:
        refs = set(step["criterion_ids"])
        _require(refs <= criterion_ids)
        covered.update(refs)
    _require(covered == criterion_ids)
    _require(all(type(number) is int and number > 0 for number in value["budget"].values()))
    for field in ("template_files", "positive_reference_files"):
        _file_map(value[field])
    controls = value["negative_controls"]
    _require(len({control["name"] for control in controls}) == len(controls))
    for control in controls:
        _file_map(control["files"])


_VALIDATORS = {"guided_task_v1": _guided_task, "task_proposal_v1": _task_proposal}


def validate_output(task: PreparedTask, *, text: str) -> dict | None:
    """Return independently owned JSON, or None for a plain-text contract.

    Completion, meaning, code execution and approval remain separate decisions.
    No fences, repairs, normalization, callbacks or imports from catalog data.
    """
    if type(text) is not str:
        raise CatalogError("invalid_output", "Output must be text.")
    contract = task.output_contract
    if "json_schema" not in contract:
        _require("validator" not in contract)
        return None
    try:
        schema = contract["json_schema"]
        _local_schema(schema, document_only=True)
        Draft202012Validator.check_schema(schema)
        value = loads(text)
        _require(type(value) is dict)
        _validate_json(schema, value, "invalid_output", "Structured output")
        identifier = contract.get("validator")
        if identifier is not None:
            _require(identifier in _VALIDATORS)
            _VALIDATORS[identifier](value)
        return value
    except (CatalogError, SchemaError, RecursionError, KeyError, TypeError, AttributeError):
        raise CatalogError("invalid_output", "Output does not satisfy its declared JSON contract.") from None
