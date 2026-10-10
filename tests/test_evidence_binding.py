"""Review identity must follow the effective evidence of each case."""
from dataclasses import replace
from hashlib import sha256
import json

import pytest

from instruction_catalog import Catalog, CatalogError, ExecutionProfile
from instruction_catalog.evaluation import evaluate
from test_catalog import resources
from test_evaluation import outputs_for, review_for, reviewed_copy


def execution():
    return ExecutionProfile("synthetic-model", "test-revision", "synthetic-tokenizer", "test-build", "test-template", 2048, 256, sampling={"temperature": 0})


def bound_review(catalog, instruction, outputs, profile=None):
    report = evaluate(catalog, instruction, profile or execution(), outputs)
    return {"schema_version": 2, "reviewed_by": "Synthetic reviewer", "cases": {
        item["id"]: {"evidence_sha256": item["evidence_sha256"], "assessments": {
            criterion["id"]: {"passed": True, "note": "Synthetic fixture only."}
            for criterion in item["human_review"]}}
        for item in report["cases"]}}


def test_unbound_legacy_review_is_rejected():
    catalog = reviewed_copy(Catalog())
    legacy = {"reviewed_by": "Synthetic reviewer", "cases": {}}
    with pytest.raises(CatalogError) as error:
        evaluate(catalog, "translate_text", execution(), outputs_for(catalog), legacy)
    assert error.value.code == "invalid_evaluation"
    assert "schema_version" in str(error.value)


def test_changed_response_cannot_reuse_review():
    catalog = reviewed_copy(Catalog())
    outputs = outputs_for(catalog)
    review = review_for(catalog)
    outputs[next(iter(outputs))]["text"] += " Changed answer."
    with pytest.raises(CatalogError) as error:
        evaluate(catalog, "translate_text", execution(), outputs, review)
    assert error.value.code == "review_mismatch"


@pytest.mark.parametrize("change", ["input", "assertions", "rubric", "template", "profile", "model", "usage", "reason"])
def test_effective_evidence_changes_invalidate_review(change):
    data = resources()
    catalog = Catalog(data)
    outputs = outputs_for(catalog)
    profile = execution()
    review = bound_review(catalog, "translate_text", outputs, profile)
    if change in {"input", "assertions", "rubric", "profile"}:
        suite = json.loads(data["cases/translate_text.json"])
        case = suite["cases"][0]
        if change == "input":
            case["input"]["content"] += " Changed source."
        elif change == "assertions":
            case["assertions"]["not_contains"].append("different")
        elif change == "rubric":
            case["rubric"][0]["criterion"] += " Changed criterion."
        else:
            manifest = json.loads(data["manifests/translate_text.json"])
            manifest["profiles"]["deep"] = manifest["profiles"]["medium"].copy()
            data["manifests/translate_text.json"] = json.dumps(manifest)
            case["profile"] = "deep"
        data["cases/translate_text.json"] = json.dumps(suite)
        catalog = Catalog(data)
    elif change == "template":
        data["blocks/fidelity.md.j2"] += " New instruction."
        catalog = Catalog(data)
    elif change == "model":
        profile = replace(profile, model_revision="different")
    elif change == "usage":
        outputs[next(iter(outputs))]["usage"] = {"completion_tokens": 12}
    else:
        outputs[next(iter(outputs))]["finish_reason"] = "length"
    with pytest.raises(CatalogError) as error:
        evaluate(catalog, "translate_text", profile, outputs, review)
    assert error.value.code == "review_mismatch"


def test_only_effective_case_changes_its_digest():
    data = resources()
    catalog = Catalog(data)
    outputs = outputs_for(catalog)
    before = evaluate(catalog, "translate_text", execution(), outputs)
    first = next(iter(outputs))
    outputs[first]["text"] += " Changed output."
    after = evaluate(catalog, "translate_text", execution(), outputs)
    assert before["cases"][0]["evidence_sha256"] != after["cases"][0]["evidence_sha256"]
    assert before["cases"][1]["evidence_sha256"] == after["cases"][1]["evidence_sha256"]
    suite = json.loads(data["cases/translate_text.json"])
    suite["cases"][0]["input"]["content"] += " Changed source."
    data["cases/translate_text.json"] = json.dumps(suite)
    changed = evaluate(Catalog(data), "translate_text", execution(), outputs)
    assert after["cases_sha256"] != changed["cases_sha256"]
    assert after["cases"][1]["evidence_sha256"] == changed["cases"][1]["evidence_sha256"]
    review = bound_review(catalog, "translate_text", outputs)
    del review["cases"][first]
    assert evaluate(Catalog(data), "translate_text", execution(), outputs, review)["status"] == "pending_review"


def test_canonical_metadata_order_and_exact_text():
    catalog = Catalog()
    outputs = outputs_for(catalog)
    case_id = next(iter(outputs))
    outputs[case_id]["usage"] = {"z": 1, "a": {"other": [2, 1]}}
    outputs[case_id]["text"] += " café\nline"
    first = evaluate(catalog, "translate_text", execution(), outputs)
    outputs[case_id]["usage"] = {"a": {"other": [2, 1]}, "z": 1}
    assert evaluate(catalog, "translate_text", execution(), outputs) == first
    outputs[case_id]["text"] = outputs[case_id]["text"].replace("café", "cafe\u0301")
    changed = evaluate(catalog, "translate_text", execution(), outputs)
    assert first["cases"][0]["evidence_sha256"] != changed["cases"][0]["evidence_sha256"]


def test_malformed_json_cannot_pass_positive_review():
    catalog = reviewed_copy(Catalog(), "plan_task")
    outputs = outputs_for(catalog, "plan_task")
    review = bound_review(catalog, "plan_task", outputs)
    report = evaluate(catalog, "plan_task", execution(), outputs, review)
    assert report["status"] == "failed"
    assert all(item["output_validation"] == "failed" for item in report["cases"])
    assert all(item["completion"] == "complete" for item in report["cases"])


@pytest.mark.parametrize("digest", ["short", "A" * 64, 1])
def test_invalid_digest_is_input_error(digest):
    catalog = Catalog()
    outputs = outputs_for(catalog)
    review = bound_review(catalog, "translate_text", outputs)
    review["cases"][next(iter(outputs))]["evidence_sha256"] = digest
    with pytest.raises(CatalogError) as error:
        evaluate(catalog, "translate_text", execution(), outputs, review)
    assert error.value.code == "invalid_evaluation"


def test_serialization_v1_fixed_ascii_utf8_vector():
    from instruction_catalog.evaluation import _evidence_digest
    payload = {"z": [2, 1], "a": "café\n"}
    encoded = b'{"a":"caf\\u00e9\\n","z":[2,1]}'
    assert _evidence_digest(payload) == sha256(encoded).hexdigest()


def test_absent_and_explicit_usage_are_distinct_supplied_evidence():
    catalog = Catalog()
    outputs = outputs_for(catalog)
    before = evaluate(catalog, "translate_text", execution(), outputs)
    outputs[next(iter(outputs))]["usage"] = None
    after = evaluate(catalog, "translate_text", execution(), outputs)
    assert before["cases"][0]["evidence_sha256"] != after["cases"][0]["evidence_sha256"]
