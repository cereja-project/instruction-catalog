"""Synthetic evidence tests, not model behavior qualification."""

from copy import deepcopy
import json
from pathlib import Path

import pytest

from instruction_catalog.catalog import Catalog
from instruction_catalog.contracts import ExecutionProfile
from instruction_catalog.errors import CatalogError
from instruction_catalog.evaluation import evaluate


@pytest.fixture
def catalog():
    return Catalog()


@pytest.fixture
def execution_profile():
    return ExecutionProfile(model_id="synthetic-model", model_revision="test-revision",
                            tokenizer_id="synthetic-tokenizer", server_build="test-build",
                            chat_template="test-template", context_tokens=2048,
                            max_output_tokens=256, sampling={"temperature": 0})


def outputs_for(catalog, instruction="translate_text"):
    return {
        case["id"]: {"text": " ".join(case["assertions"]["contains"]) or "Synthetic response.",
                     "finish_reason": "stop"}
        for case in catalog.cases(instruction)["cases"]
    }


def review_for(catalog, instruction="translate_text", outputs=None):
    execution = ExecutionProfile(model_id="synthetic-model", model_revision="test-revision",
                                 tokenizer_id="synthetic-tokenizer", server_build="test-build",
                                 chat_template="test-template", context_tokens=2048,
                                 max_output_tokens=256, sampling={"temperature": 0})
    report = evaluate(catalog, instruction, execution, outputs if outputs is not None else outputs_for(catalog, instruction))
    return {"schema_version": 2, "reviewed_by": "Synthetic fixture reviewer", "cases": {
        case["id"]: {"evidence_sha256": case["evidence_sha256"], "assessments": {
            item["id"]: {"passed": True, "note": "Synthetic assessment fixture only."}
            for item in case["human_review"]}}
        for case in report["cases"]}}


def reviewed_copy(catalog, instruction="translate_text", forbidden=None, reviewer="Synthetic case reviewer"):
    # Only this in-memory fixture marks a suite reviewed; bundled files remain drafts.
    data_path = Path(__file__).resolve().parents[1] / "src" / "instruction_catalog" / "data"
    resources = {path.relative_to(data_path).as_posix(): path.read_text(encoding="utf-8")
                 for path in data_path.rglob("*") if path.is_file()}
    suite = catalog.cases(instruction)
    suite.update(review_status="reviewed", reviewed_by=reviewer)
    if forbidden is not None:
        suite["cases"][0]["assertions"]["not_contains"].append(forbidden)
    resources[f"cases/{instruction}.json"] = json.dumps(suite)
    return Catalog(resources)


def test_no_review_keeps_semantics_pending_and_has_reproducible_metadata(catalog, execution_profile):
    outputs = outputs_for(catalog)
    before = deepcopy(outputs)
    report = evaluate(catalog, "translate_text", execution_profile, outputs)
    assert report == evaluate(catalog, "translate_text", execution_profile, outputs)
    assert outputs == before
    assert report["status"] == "pending_review"
    assert report["qualification"] == "blocked"
    assert report["pilot_accepted"] is False
    assert report["execution_profile"] == execution_profile.to_dict()
    assert report["catalog_version"] == catalog.version
    case = catalog.cases("translate_text")["cases"][0]
    prepared = catalog.prepare("translate_text", **case["input"])
    assert report["cases_sha256"] == prepared.provenance["cases_sha256"]
    assert all(item["status"] == "pending" for result in report["cases"] for item in result["human_review"])
    assert all(result["usage"] is None and "text" not in result for result in report["cases"])


def test_draft_cases_cannot_qualify_despite_declared_passing_review(catalog, execution_profile):
    report = evaluate(catalog, "translate_text", execution_profile,
                      outputs_for(catalog), review_for(catalog))
    assert report["case_review_status"] == "draft"
    assert report["status"] == "pending_review"
    assert report["qualification"] == "blocked"


def test_reviewed_cases_and_assessments_only_make_evidence_ready_for_maintainer(catalog, execution_profile):
    catalog = reviewed_copy(catalog)
    report = evaluate(catalog, "translate_text", execution_profile,
                      outputs_for(catalog), review_for(catalog))
    assert report["status"] == "criteria_passed"
    assert report["qualification"] == "eligible_for_maintainer_review"
    assert report["pilot_accepted"] is False
    assert report["integration_evidence"] == "not_evaluated"


def test_partial_review_stays_pending(catalog, execution_profile):
    catalog = reviewed_copy(catalog)
    review = review_for(catalog)
    first_case = next(iter(review["cases"]))
    first_criterion = next(iter(review["cases"][first_case]["assessments"]))
    del review["cases"][first_case]["assessments"][first_criterion]
    report = evaluate(catalog, "translate_text", execution_profile, outputs_for(catalog), review)
    assert report["status"] == "pending_review"
    assert report["cases"][0]["human_review"][0]["status"] == "pending"


def test_blank_case_reviewer_prevents_qualification(catalog, execution_profile):
    catalog = reviewed_copy(catalog, reviewer=" ")
    report = evaluate(catalog, "translate_text", execution_profile,
                      outputs_for(catalog), review_for(catalog))
    assert report["status"] == "pending_review"
    assert report["qualification"] == "blocked"


def test_explicit_failed_review_blocks_even_when_all_objective_checks_pass(catalog, execution_profile):
    review = review_for(catalog)
    first_case = next(iter(review["cases"]))
    first_criterion = next(iter(review["cases"][first_case]["assessments"]))
    review["cases"][first_case]["assessments"][first_criterion]["passed"] = False
    report = evaluate(catalog, "translate_text", execution_profile, outputs_for(catalog), review)
    assert report["status"] == "failed"
    assert report["cases"][0]["human_review"][0]["status"] == "failed"


def test_objective_substrings_are_case_sensitive(catalog, execution_profile):
    outputs = outputs_for(catalog)
    outputs["names_numbers_uncertainty"]["text"] = "alice Aster AST-204"
    report = evaluate(catalog, "translate_text", execution_profile, outputs)
    assert report["status"] == "failed"
    check = next(item for item in report["cases"][0]["objective"] if item["expected"] == "Alice")
    assert check["passed"] is False


def test_forbidden_substring_failure_and_success(catalog, execution_profile):
    catalog = reviewed_copy(catalog, forbidden="FORBIDDEN_MARKER")
    outputs = outputs_for(catalog)
    outputs["names_numbers_uncertainty"]["text"] += " FORBIDDEN_MARKER"
    report = evaluate(catalog, "translate_text", execution_profile, outputs, review_for(catalog, outputs=outputs))
    assert report["status"] == "failed"
    check = next(item for item in report["cases"][0]["objective"] if item["kind"] == "not_contains")
    assert check["passed"] is False
    outputs["names_numbers_uncertainty"]["text"] = outputs["names_numbers_uncertainty"]["text"].replace("FORBIDDEN_MARKER", "forbidden_marker")
    assert evaluate(catalog, "translate_text", execution_profile, outputs, review_for(catalog, outputs=outputs))["status"] == "criteria_passed"


@pytest.mark.parametrize("reason, text, completion", [
    ("length", "A response", "incomplete"),
    (None, "A response", "incomplete"),
    ("tool_calls", "A response", "rejected"),
    ("function_call", "A response", "rejected"),
    ("stop", "  ", "incomplete"),
])
def test_incomplete_and_tool_request_outputs_cannot_pass(catalog, execution_profile, reason, text, completion):
    outputs = outputs_for(catalog, "summarize_text")
    case_id = next(iter(outputs))
    outputs[case_id] = {"text": text, "finish_reason": reason}
    report = evaluate(catalog, "summarize_text", execution_profile, outputs)
    assert report["cases"][0]["completion"] == completion
    assert report["status"] == "failed"


@pytest.mark.parametrize("change", ["missing_case", "extra_case", "extra_field", "missing_text", "wrong_type", "invalid_usage"])
def test_invalid_outputs_fail_without_echoing_content(catalog, execution_profile, change):
    marker = "synthetic-private-value"
    outputs = outputs_for(catalog)
    case_id = next(iter(outputs))
    if change == "missing_case":
        del outputs[case_id]
    elif change == "extra_case":
        outputs[marker] = {"text": marker, "finish_reason": "stop"}
    elif change == "extra_field":
        outputs[case_id][marker] = marker
    elif change == "missing_text":
        del outputs[case_id]["text"]
    elif change == "wrong_type":
        outputs[case_id]["text"] = {marker: marker}
    else:
        outputs[case_id]["usage"] = marker
    with pytest.raises(CatalogError) as error:
        evaluate(catalog, "translate_text", execution_profile, outputs)
    assert error.value.code == "invalid_evaluation"
    assert marker not in str(error.value)


@pytest.mark.parametrize("change", ["blank_reviewer", "extra_case", "extra_criterion", "self_score", "non_boolean", "blank_note"])
def test_review_requires_explicit_rubric_assessments(catalog, execution_profile, change):
    marker = "synthetic-private-value"
    review = review_for(catalog)
    case_id = next(iter(review["cases"]))
    criterion_id = next(iter(review["cases"][case_id]["assessments"]))
    assessment = review["cases"][case_id]["assessments"][criterion_id]
    if change == "blank_reviewer":
        review["reviewed_by"] = " "
    elif change == "extra_case":
        review["cases"][marker] = {}
    elif change == "extra_criterion":
        review["cases"][case_id]["assessments"][marker] = {"passed": True, "note": marker}
    elif change == "self_score":
        assessment["self_score"] = 10
    elif change == "non_boolean":
        assessment["passed"] = 1
    else:
        assessment["note"] = " "
    with pytest.raises(CatalogError) as error:
        evaluate(catalog, "translate_text", execution_profile, outputs_for(catalog), review)
    assert error.value.code == "invalid_evaluation"
    assert marker not in str(error.value)


def test_usage_is_preserved_without_inventing_missing_metrics(catalog, execution_profile):
    outputs = outputs_for(catalog)
    case_id = next(iter(outputs))
    outputs[case_id]["usage"] = {"completion_tokens": 12}
    report = evaluate(catalog, "translate_text", execution_profile, outputs)
    assert report["cases"][0]["usage"] == {"completion_tokens": 12}
    assert report["cases"][1]["usage"] is None
    report["cases"][0]["usage"]["completion_tokens"] = 99
    assert outputs[case_id]["usage"]["completion_tokens"] == 12
