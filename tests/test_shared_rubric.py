import json

import pytest

from instruction_catalog import Catalog, CatalogError
from instruction_catalog.evaluation import evaluate
from test_catalog import resources
from test_evidence_binding import bound_review, execution
from test_evaluation import outputs_for, reviewed_copy


def shared_catalog(collision=False):
    data = resources()
    suite = json.loads(data["cases/summarize_text.json"])
    identifier = suite["cases"][0]["rubric"][0]["id"] if collision else "synthetic_no_followup"
    suite["shared_rubric"] = [{"id": identifier, "criterion": "No automatic follow-up questions."}]
    data["cases/summarize_text.json"] = json.dumps(suite)
    return Catalog(data)


def test_shared_criterion_can_reject_an_otherwise_acceptable_partial_source():
    catalog = reviewed_copy(shared_catalog(), "summarize_text")
    outputs = outputs_for(catalog, "summarize_text")
    outputs["partial_source"]["text"] = "Only the supplied fragment is available. Want more help?"
    review = bound_review(catalog, "summarize_text", outputs)
    review["cases"]["partial_source"]["assessments"]["synthetic_no_followup"]["passed"] = False
    report = evaluate(catalog, "summarize_text", execution(), outputs, review)
    result = next(item for item in report["cases"] if item["id"] == "partial_source")
    assert result["status"] == "failed"
    assert all(item["passed"] for item in result["objective"])
    assert all(item["status"] == "passed" for item in result["human_review"] if item["id"] != "synthetic_no_followup")


def test_missing_shared_assessment_stays_pending():
    catalog = reviewed_copy(shared_catalog(), "summarize_text")
    outputs = outputs_for(catalog, "summarize_text")
    review = bound_review(catalog, "summarize_text", outputs)
    del review["cases"]["partial_source"]["assessments"]["synthetic_no_followup"]
    assert evaluate(catalog, "summarize_text", execution(), outputs, review)["status"] == "pending_review"


def test_shared_and_case_ids_cannot_collide():
    with pytest.raises(CatalogError) as error:
        shared_catalog(collision=True)
    assert error.value.code == "invalid_cases"


def test_duplicate_shared_ids_are_rejected():
    data = resources()
    suite = json.loads(data["cases/summarize_text.json"])
    suite["shared_rubric"] = [{"id": "shared", "criterion": "One"}, {"id": "shared", "criterion": "Two"}]
    data["cases/summarize_text.json"] = json.dumps(suite)
    with pytest.raises(CatalogError) as error:
        Catalog(data)
    assert error.value.code == "invalid_cases"
