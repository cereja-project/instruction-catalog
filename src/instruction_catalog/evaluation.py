"""Evaluate supplied output evidence without inference, storage or release approval."""

from __future__ import annotations

from hashlib import sha256
import json
import re

from .catalog import Catalog
from .contracts import ExecutionProfile, json_data
from .errors import CatalogError
from .output_validation import validate_output


def _invalid(message: str) -> CatalogError:
    return CatalogError("invalid_evaluation", message)


def _object(value, message: str) -> dict:
    if type(value) is not dict:
        raise _invalid(message)
    return value


def _json_snapshot(value):
    try:
        return json_data(value)
    except CatalogError:
        raise _invalid("Evaluation evidence must contain only finite JSON data.") from None


def _review(review: dict | None, cases: list[dict]) -> tuple[str | None, dict]:
    if review is None:
        return None, {}
    review = _object(_json_snapshot(review), "Review must be a JSON object.")
    if (set(review) != {"schema_version", "reviewed_by", "cases"}
            or type(review["schema_version"]) is not int or review["schema_version"] != 2):
        raise _invalid("Review requires schema_version 2, reviewed_by and cases. Preserve legacy files; use report digests for a new review.")
    reviewer = review["reviewed_by"]
    if type(reviewer) is not str or not reviewer.strip():
        raise _invalid("Review must identify a nonempty reviewer.")
    assessments = _object(review["cases"], "Review cases must be a JSON object.")
    case_map = {case["id"]: case for case in cases}
    if set(assessments) - set(case_map):
        raise _invalid("Review contains a case outside the declared suite.")
    for case_id, values in assessments.items():
        values = _object(values, "Each case review must be a JSON object.")
        if set(values) != {"evidence_sha256", "assessments"}:
            raise _invalid("Each case review requires evidence_sha256 and assessments.")
        digest = values["evidence_sha256"]
        if type(digest) is not str or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise _invalid("Review evidence_sha256 must be a lowercase SHA-256 digest.")
        values = _object(values["assessments"], "Case assessments must be a JSON object.")
        rubric_ids = {item["id"] for item in case_map[case_id]["rubric"]}
        if set(values) - rubric_ids:
            raise _invalid("Review contains an undeclared rubric criterion.")
        for assessment in values.values():
            assessment = _object(assessment, "Rubric assessments must be JSON objects.")
            if set(assessment) != {"passed", "note"}:
                raise _invalid("Rubric assessments require only passed and note fields.")
            if type(assessment["passed"]) is not bool:
                raise _invalid("Rubric passed values must be booleans.")
            if type(assessment["note"]) is not str or not assessment["note"].strip():
                raise _invalid("Rubric assessments require a nonempty review note.")
    return reviewer, assessments


def _evidence_digest(value: dict) -> str:
    """Serialization v1: finite JSON, sorted objects, ordered arrays, ASCII/UTF-8.

    Strings are exact, with no Unicode or whitespace normalization. This is a
    project format, not a claim of conformance to an external canonical standard.
    """
    serialized = json.dumps(value, sort_keys=True, separators=(",", ":"),
                            ensure_ascii=True, allow_nan=False)
    return sha256(serialized.encode("utf-8")).hexdigest()


def _completion(text: str, finish_reason: str | None) -> str:
    if finish_reason in ("tool_calls", "function_call"):
        return "rejected"
    if finish_reason == "stop" and text.strip():
        return "complete"
    return "incomplete"


def evaluate(catalog: Catalog, instruction_id: str,
             execution_profile: ExecutionProfile, outputs: dict[str, dict],
             review: dict | None = None) -> dict:
    """Check every declared case and report review readiness, never approval.

    ``outputs`` maps every case ID to text, finish_reason and optional usage.
    ``review`` declares schema_version 2, reviewed_by and cases. Each case has
    evidence_sha256 from an unreviewed report and explicit rubric assessments.
    This declaration does not authenticate the reviewer or model.
    Missing assessments remain pending. Unknown fields or IDs are rejected.
    """
    if not isinstance(execution_profile, ExecutionProfile):
        raise _invalid("An ExecutionProfile is required for evaluation evidence.")
    profile_data = _json_snapshot(execution_profile.to_dict())
    suite = catalog.cases(instruction_id)
    cases = [{**case, "rubric": suite.get("shared_rubric", []) + case["rubric"]}
             for case in suite["cases"]]
    outputs = _object(_json_snapshot(outputs), "Outputs must be a JSON object.")
    if set(outputs) != {case["id"] for case in cases}:
        raise _invalid("Outputs must cover exactly all declared case identifiers.")
    reviewer, assessments = _review(review, cases)
    suite_reviewer = suite.get("reviewed_by")
    suite_reviewed = (suite["review_status"] == "reviewed"
                      and type(suite_reviewer) is str and bool(suite_reviewer.strip()))
    results = []
    provenance = None
    for case in cases:
        supplied = _object(outputs[case["id"]], "Each output must be a JSON object.")
        if not {"text", "finish_reason"} <= set(supplied) or set(supplied) - {"text", "finish_reason", "usage"}:
            raise _invalid("Each output requires text and finish_reason, with optional usage.")
        text = supplied["text"]
        finish_reason = supplied["finish_reason"]
        usage = supplied.get("usage")
        if type(text) is not str or (finish_reason is not None and type(finish_reason) is not str):
            raise _invalid("Output text and completion metadata have invalid types.")
        if usage is not None and type(usage) is not dict:
            raise _invalid("Reported usage must be a JSON object.")
        task = catalog.prepare(instruction_id, **case["input"], profile=case["profile"])
        if provenance is None:
            provenance = task.provenance
        task_data = task.to_dict()
        # Whole-suite hashing remains report provenance, not per-case identity.
        del task_data["provenance"]["cases_sha256"]
        # A source lock binds the whole suite, whereas a review binds one case.
        # Keep identity metadata/contract but exclude suite-wide resource hashes.
        identity = task_data["provenance"].get("identity")
        if identity is not None:
            identity.pop("content_sha256")
            identity["resources"].pop(catalog.describe(instruction_id)["cases"], None)
        evidence_sha256 = _evidence_digest({
            "evidence_serialization_version": 1, "task": task_data, "case": case,
            "suite": {key: value for key, value in suite.items() if key not in ("cases", "shared_rubric")},
            "execution_profile": profile_data,
            "output": supplied,
        })
        case_review = assessments.get(case["id"])
        if case_review is not None and case_review["evidence_sha256"] != evidence_sha256:
            raise CatalogError("review_mismatch", "Review does not match the effective case evidence. Review changed cases again.")
        try:
            output_validation = "not_applicable" if validate_output(task, text=text) is None else "passed"
        except CatalogError as error:
            if error.code != "invalid_output":
                raise
            output_validation = "failed"
        objective = []
        for kind in ("contains", "not_contains"):
            for expected in case["assertions"][kind]:
                present = expected in text
                objective.append({"kind": kind, "expected": expected,
                                  "passed": present if kind == "contains" else not present})
        human = []
        case_assessments = {} if case_review is None else case_review["assessments"]
        for criterion in case["rubric"]:
            assessment = case_assessments.get(criterion["id"])
            human.append({
                "id": criterion["id"], "criterion": criterion["criterion"],
                "status": ("pending" if assessment is None else
                           "passed" if assessment["passed"] else "failed"),
                "note": None if assessment is None else assessment["note"],
            })
        completion = _completion(text, finish_reason)
        failed = (completion != "complete" or output_validation == "failed"
                  or any(not item["passed"] for item in objective)
                  or any(item["status"] == "failed" for item in human))
        pending = not suite_reviewed or any(item["status"] == "pending" for item in human)
        status = "failed" if failed else "pending_review" if pending else "criteria_passed"
        results.append({
            "id": case["id"], "profile": case["profile"], "status": status,
            "completion": completion, "finish_reason": finish_reason, "usage": usage,
            "output_sha256": sha256(text.encode("utf-8", errors="surrogatepass")).hexdigest(),
            "evidence_sha256": evidence_sha256, "output_validation": output_validation,
            "objective": objective, "human_review": human,
            "provenance": task.provenance,
        })
    statuses = {result["status"] for result in results}
    status = ("failed" if "failed" in statuses else
              "pending_review" if "pending_review" in statuses else "criteria_passed")
    return {
        "schema_version": 2, "evidence_serialization_version": 1, "instruction_id": instruction_id,
        "catalog_version": catalog.version,
        "cases_sha256": provenance["cases_sha256"],
        "case_review_status": suite["review_status"],
        "case_reviewed_by": suite.get("reviewed_by"),
        "execution_profile": profile_data, "reviewed_by": reviewer,
        "status": status,
        "qualification": "eligible_for_maintainer_review" if status == "criteria_passed" else "blocked",
        "pilot_accepted": False, "integration_evidence": "not_evaluated",
        "cases": results,
    }
