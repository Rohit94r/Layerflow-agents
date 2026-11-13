"""Pack eval fixtures: every built-in pack ships executable cases and passes
graph/schema/dataset validation before release.

The fixtures are deliberately deterministic and tool-only; they do not call a
model, so they can run in CI and act as regression tests for the shipped packs.
"""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace

import pytest
from jsonschema import Draft202012Validator

from app.core.config import get_settings
from app.core.errors import ApiError
from app.packs.catalog import PACKS
from app.services.workflows import resolve_refs, validate_graph, validate_schema
from app.tools import registry as tools

FIXTURE_DIR = get_settings().evals_dir / "packs"


def _load_fixtures() -> dict[str, dict]:
    out = {}
    for path in sorted(FIXTURE_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        out[data["pack"]] = data
    return out


async def _run_tool_graph(graph: dict, inputs: dict, *, allowed_tools: set[str]) -> dict:
    steps = {step["id"]: step for step in graph["steps"]}
    ctx = SimpleNamespace(tool_allowlist=allowed_tools, tenant_id=uuid.uuid4(), provider=None)
    outputs: dict[str, object] = {}
    current = graph["start"]
    for _ in range(64):
        step = steps[current]
        if step["type"] == "end":
            return outputs.get(step.get("output_from"), {})
        if step["type"] != "tool":
            raise AssertionError(f"fixture runner only supports tool/end steps, saw {step['type']}")
        data = resolve_refs(step.get("input") or {}, inputs=inputs, outputs=outputs)
        outputs[current] = await tools.execute(step["tool"], data, ctx)
        current = step["next"]
    raise AssertionError("fixture graph did not terminate")


def test_every_pack_has_a_fixture_file():
    fixtures = _load_fixtures()
    assert set(fixtures) == set(PACKS), f"missing fixtures: {set(PACKS) - set(fixtures)}"


@pytest.mark.parametrize("slug", sorted(PACKS))
def test_pack_graphs_schemas_tools_and_scopes_are_valid(slug):
    pack = PACKS[slug]
    fixture = _load_fixtures()[slug]
    allowed_scopes = set(pack.get("allowed_scopes") or [])
    for tool_slug in pack["required_tools"]:
        assert tool_slug in tools.TOOLS, f"{slug} requires unregistered tool {tool_slug}"
        assert tools.TOOLS[tool_slug].permission_scope in allowed_scopes, (
            f"{slug} tool {tool_slug} needs scope {tools.TOOLS[tool_slug].permission_scope}"
        )
    workflow_slugs = {workflow["slug"] for workflow in pack["workflows"]}
    fixture_slugs = {case["workflow"] for case in fixture["cases"]}
    assert fixture_slugs <= workflow_slugs, f"fixture references unknown workflow(s): {fixture_slugs - workflow_slugs}"
    for workflow in pack["workflows"]:
        validate_graph(workflow["graph"])
        Draft202012Validator.check_schema(workflow["input_schema"])
        Draft202012Validator.check_schema(workflow["output_schema"])


@pytest.mark.asyncio
@pytest.mark.parametrize("slug", sorted(PACKS))
async def test_pack_fixture_cases_pass(slug):
    pack = PACKS[slug]
    fixture = _load_fixtures()[slug]
    workflows = {workflow["slug"]: workflow for workflow in pack["workflows"]}
    allowed_tools = set(pack["required_tools"])
    for case in fixture["cases"]:
        workflow = workflows[case["workflow"]]
        validate_schema(workflow["input_schema"], case["input"], code="fixture_input_invalid")
        if case["expect"].get("error"):
            with pytest.raises(ApiError) as excinfo:
                await _run_tool_graph(workflow["graph"], case["input"], allowed_tools=allowed_tools)
            assert excinfo.value.code == case["expect"]["error"], case["id"]
            continue
        output = await _run_tool_graph(workflow["graph"], case["input"], allowed_tools=allowed_tools)
        validate_schema(workflow["output_schema"], output, code="fixture_output_invalid")
        value = output.get("value", {})
        for key, expected in (case["expect"].get("value") or {}).items():
            assert value.get(key) == expected, (case["id"], key)
        for key in case["expect"].get("absent") or []:
            assert key not in value, (case["id"], key)
