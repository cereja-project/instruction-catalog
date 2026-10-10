"""Strict structure and invariants, without executing proposal code."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from instruction_catalog import Catalog, CatalogError, make_result
from test_contracts import profile


def example(identifier):
    return json.loads((Path(__file__).parent / "fixtures" / (identifier + ".json")).read_text(encoding="utf-8"))


def validate(identifier, value):
    from instruction_catalog import validate_output
    return validate_output(Catalog().prepare(identifier, "Authorized input"), text=json.dumps(value))


@pytest.mark.parametrize("identifier", ["plan_task", "prepare_task"])
def test_valid_structured_output_is_independent(identifier):
    source = example(identifier)
    result = validate(identifier, source)
    assert result == source
    result.clear()
    assert validate(identifier, source) == source
    assert Catalog().describe(identifier)["output_contract"]["format"] == "text"


def test_plain_output_and_completion_remain_separate():
    from instruction_catalog import validate_output
    task = Catalog().prepare("shorten_text", "text")
    assert validate_output(task, text="plain text") is None
    with pytest.raises(CatalogError) as error:
        validate_output(task, text={})
    assert error.value.code == "invalid_output"
    structured = Catalog().prepare("plan_task", "Authorized input")
    assert make_result(structured, profile(), text="invalid JSON", finish_reason="stop").status == "complete"


@pytest.mark.parametrize("text", ["{", "```json\n{}\n```", "{} extra", "[]", "null", '{"a":1,"a":2}', '{"a":NaN}', '{"a":Infinity}', '{"a":1e999}', '{"secret":"PRIVATE_MARKER"}'])
def test_malformed_output_is_controlled_and_private(text):
    from instruction_catalog import validate_output
    with pytest.raises(CatalogError) as error:
        validate_output(Catalog().prepare("plan_task", "Authorized input"), text=text)
    assert error.value.code == "invalid_output"
    assert "PRIVATE_MARKER" not in str(error.value)


def question(identifier="question"):
    return {"id": identifier, "question": "Which option?", "reason": "It changes behavior.", "options": ["A", "B"]}


@pytest.mark.parametrize("mutation", [
    lambda v: v.update(unknown=True),
    lambda v: v.update(questions=[question("question_" + str(i)) for i in range(4)]),
    lambda v: v.update(questions=[question(), question()], ready_for_review=False),
    lambda v: v.update(questions=[question()]),
    lambda v: v.update(proposed_brief=" "),
    lambda v: v.update(ready_for_review=1),
    lambda v: v.update(questions=[question() | {"options": ["A", "B", "C", "D", "E"]}], ready_for_review=False),
    lambda v: v.update(questions=[question() | {"options": [{"label": "A"}]}], ready_for_review=False),
])
def test_planning_invariants(mutation):
    value = example("plan_task")
    mutation(value)
    with pytest.raises(CatalogError) as error:
        validate("plan_task", value)
    assert error.value.code == "invalid_output"


def test_unready_brief_without_questions_is_not_implicit_readiness():
    value = example("plan_task") | {"ready_for_review": False}
    assert validate("plan_task", value)["ready_for_review"] is False
    value.update(questions=[question()])
    assert validate("plan_task", value) == value


@pytest.mark.parametrize("mutation", [
    lambda v: v["requirements"].append(deepcopy(v["requirements"][0])),
    lambda v: v["acceptance_criteria"].append(deepcopy(v["acceptance_criteria"][0])),
    lambda v: v["requirements"].append({"id": "R2", "text": "Uncovered requirement"}),
    lambda v: v["acceptance_criteria"][0].update(requirement_ids=["unknown"]),
    lambda v: v["validation_plan"][0].update(criterion_ids=["unknown"]),
    lambda v: v["validation_plan"].clear(),
    lambda v: v["acceptance_criteria"][0].update(method="manual"),
    lambda v: v["negative_controls"].append(deepcopy(v["negative_controls"][0])),
    lambda v: v.update(unknown="PRIVATE_MARKER"),
    lambda v: v.update(objective=" "),
])
def test_task_coverage_and_types(mutation):
    value = example("prepare_task")
    mutation(value)
    with pytest.raises(CatalogError) as error:
        validate("prepare_task", value)
    assert error.value.code == "invalid_output"
    assert "PRIVATE_MARKER" not in str(error.value)


@pytest.mark.parametrize("budget", [True, 0, -1, 1.5, 25.0, "25"])
def test_budget_is_a_positive_integer(budget):
    value = example("prepare_task")
    value["budget"]["max_tokens"] = budget
    with pytest.raises(CatalogError):
        validate("prepare_task", value)


@pytest.mark.parametrize("name", ["/root.py", "../escape.py", "a/../escape.py", "C:/secret.py", "a\\b.py", "a//b.py", "./a.py", ".git/config", "NUL.py", "a./b.py", "a/", ".GIT/config", "a?b.py", ""])
def test_unsafe_file_paths_are_rejected(name):
    value = example("prepare_task")
    value["template_files"] = {name: "code"}
    with pytest.raises(CatalogError):
        validate("prepare_task", value)


@pytest.mark.parametrize("files", [{"A.py": "", "a.py": ""}, {"a": "", "a/b.py": ""}, {"A": "", "a/b.py": ""}])
def test_colliding_file_maps_are_rejected(files):
    value = example("prepare_task")
    value["positive_reference_files"] = files
    with pytest.raises(CatalogError):
        validate("prepare_task", value)


def test_generated_code_is_never_executed(tmp_path):
    value = example("prepare_task")
    marker = tmp_path / "executed"
    source = f"from pathlib import Path; Path({str(marker)!r}).write_text('executed')"
    value["verifier_code"] = source
    value["template_files"]["solution.py"] = source
    value["positive_reference_files"]["solution.py"] = source
    value["negative_controls"][0]["files"]["solution.py"] = source
    assert validate("prepare_task", value) == value
    assert not marker.exists()


def test_custom_local_schema_without_named_validator():
    from test_catalog import change_manifest, resources
    from instruction_catalog import validate_output
    data = resources()
    contract = {"json_schema": {"type": "object", "additionalProperties": False,
        "required": ["message"], "properties": {"message": {"$ref": "#/$defs/text"}},
        "$defs": {"text": {"type": "string"}}}}
    change_manifest(data, lambda manifest: manifest["output_contract"].update(contract))
    task = Catalog(data).prepare("translate_text", "text", {"target_language": "English"})
    assert validate_output(task, text='{"message":"text"}') == {"message": "text"}
    with pytest.raises(CatalogError):
        validate_output(task, text='{"message":1}')


def test_named_validator_with_incompatible_custom_schema_is_controlled():
    from instruction_catalog import PreparedTask, validate_output
    task = PreparedTask("custom", "1.0.0", "medium", "instruction", {},
                        {"json_schema": {"type": "object"}, "validator": "guided_task_v1"}, {})
    with pytest.raises(CatalogError) as error:
        validate_output(task, text="{}")
    assert error.value.code == "invalid_output"
