from dataclasses import replace

import pytest

from instruction_catalog import CatalogError, ExecutionProfile, TokenMeasurement, check_budget, make_result, prepare


def profile():
    return ExecutionProfile("model", "revision", "tokenizer", "build", "template", 1000, 200, 50)


def measurement(tokens=750, **changes):
    return replace(TokenMeasurement(tokens, "model", "tokenizer", "build", "template"), **changes)


def test_exact_boundary_and_one_token_over():
    admitted = check_budget(measurement(), profile())
    refused = check_budget(measurement(751), profile())
    assert admitted.allowed and admitted.required_tokens == 1000
    assert not refused.allowed and refused.required_tokens == 1001
    assert refused.code == "budget_exceeded"


@pytest.mark.parametrize("change", [{"model_id": "other"}, {"tokenizer_id": "other"}, {"server_build": "other"}, {"chat_template": "other"}])
def test_measurement_mismatch_blocks(change):
    assert check_budget(measurement(**change), profile()).code == "measurement_mismatch"


@pytest.mark.parametrize("data", [measurement(None), measurement(exact=False)])
def test_unknown_or_estimated_count_never_admitted(data):
    result = check_budget(data, profile())
    assert not result.allowed and result.required_tokens is None
    assert result.code == "measurement_unavailable"


@pytest.mark.parametrize("change", [
    {"context_tokens": True}, {"context_tokens": 0}, {"max_output_tokens": 0},
    {"safety_margin_tokens": -1}, {"model_id": " "}, {"unknown": 1},
    {"sampling": {"temperature": float("nan")}}, {"sampling": []},
])
def test_invalid_profiles(change):
    with pytest.raises(CatalogError):
        ExecutionProfile.from_dict(profile().to_dict() | change)


@pytest.mark.parametrize("reason,status", [("stop", "complete"), ("length", "incomplete"), (None, "incomplete"), ("content_filter", "incomplete")])
def test_completion_status_and_missing_usage(reason, status):
    task = prepare("summarize_text", "Delivery may take 12 days.")
    result = make_result(task, profile(), text="Summary", finish_reason=reason)
    assert result.status == status and result.usage is None
    assert result.to_dict()["usage"] is None
    assert "input_data" not in result.to_dict()


@pytest.mark.parametrize("reason,tools", [("tool_calls", None), ("function_call", None), ("stop", [{"name": "bash"}])])
def test_tool_requests_rejected(reason, tools):
    with pytest.raises(CatalogError) as error:
        make_result(prepare("summarize_text", "x"), profile(), text="", finish_reason=reason, tool_calls=tools)
    assert error.value.code == "unexpected_tool_call"


@pytest.mark.parametrize("text", ["", " ", "\n\t"])
def test_empty_or_reasoning_only_completion_is_incomplete(text):
    result = make_result(prepare("summarize_text", "x"), profile(), text=text, finish_reason="stop")
    assert result.status == "incomplete"
