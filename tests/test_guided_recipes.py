"""Preparation contracts do not qualify the semantic behavior of a model."""
import json

from instruction_catalog import Catalog


def test_planning_depth_changes_instructions_without_rendering_user_data():
    catalog = Catalog()
    content = json.dumps({"original_request": "{{ private_data }}", "conversation": []})
    prepared = [catalog.prepare("plan_task", content, {}, depth) for depth in ("light", "medium", "deep")]
    assert len({item.instruction for item in prepared}) == 3
    assert all(item.input_data["content"] == content for item in prepared)
    assert all("{{ private_data }}" not in item.instruction for item in prepared)
    assert catalog.describe("plan_task")["category"] == "planning"
    assert catalog.describe("plan_task")["interaction"] == "guided_task"
    assert catalog.describe("outline_text").get("interaction", "single_turn") == "single_turn"


def test_expanded_recipes_remain_drafts_with_text_contracts():
    catalog = Catalog()
    for identifier in ("plan_task", "explain_text", "outline_text", "rewrite_friendly", "shorten_text"):
        manifest = catalog.describe(identifier)
        assert manifest["status"] == "draft"
        assert manifest["output_contract"]["format"] == "text"
        result = catalog.prepare(identifier, "Authorized input", {})
        assert result.instruction and result.input_data["content"] == "Authorized input"
