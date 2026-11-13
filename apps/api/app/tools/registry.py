"""Explicit allowlist of safe platform tools. Tenants can configure data, never code."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from jsonschema import Draft202012Validator

from app.core.errors import ApiError


@dataclass(frozen=True)
class ToolSpec:
    slug: str
    name: str
    description: str
    permission_scope: str
    side_effect: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    handler: Callable[[dict[str, Any], Any], Awaitable[dict[str, Any]]]
    approval_required: bool = False
    timeout_seconds: int = 30

    def public(self) -> dict[str, Any]:
        return {k: getattr(self, k) for k in (
            "slug", "name", "description", "permission_scope", "side_effect",
            "input_schema", "output_schema", "approval_required", "timeout_seconds",
        )}


TOOLS: dict[str, ToolSpec] = {}


def register(spec: ToolSpec) -> ToolSpec:
    if spec.slug in TOOLS:
        raise ValueError(f"Duplicate tool slug {spec.slug}")
    TOOLS[spec.slug] = spec
    return spec


def _validate(schema: dict[str, Any], value: Any, code: str) -> None:
    errors = list(Draft202012Validator(schema).iter_errors(value))
    if errors:
        raise ApiError(422, code, errors[0].message)


async def _select_fields(data: dict[str, Any], _ctx: Any) -> dict[str, Any]:
    source = data["object"]
    return {"value": {key: source[key] for key in data["fields"] if key in source}}


async def _merge_objects(data: dict[str, Any], _ctx: Any) -> dict[str, Any]:
    return {"value": {**data["left"], **data["right"]}}


async def _normalize_college(data: dict[str, Any], _ctx: Any) -> dict[str, Any]:
    record = data["record"]
    name = str(record.get("institution_name") or record.get("name") or "").strip()
    website = str(record.get("website") or "").strip()
    if not name:
        raise ApiError(422, "invalid_college_record", "Institution name is required")
    return {"value": {
        "institution_name": name,
        "location": str(record.get("location") or "").strip(),
        "website": website,
        "programs": sorted({str(x).strip() for x in record.get("programs", []) if str(x).strip()}),
        "evidence": record.get("evidence") or [],
        "observed_at": record.get("observed_at"),
    }}


async def _knowledge_search(data: dict[str, Any], ctx: Any) -> dict[str, Any]:
    from app.services.knowledge import search_knowledge

    results = await search_knowledge(data["query"], ctx.tenant_id, ctx.provider, top_k=data.get("top_k", 5))
    return {"evidence": results}


register(ToolSpec(
    "data.select_fields", "Select fields", "Project an object to a named allowlist of fields.", "workflow.data.read", "read",
    {"type": "object", "required": ["object", "fields"], "properties": {"object": {"type": "object"}, "fields": {"type": "array", "items": {"type": "string"}, "maxItems": 100}}, "additionalProperties": False},
    {"type": "object", "required": ["value"], "properties": {"value": {"type": "object"}}, "additionalProperties": False}, _select_fields,
))
register(ToolSpec(
    "knowledge.search", "Search workspace knowledge", "Retrieve tenant-authorized chunks with source citations.", "knowledge.read", "read",
    {"type": "object", "required": ["query"], "properties": {"query": {"type": "string", "minLength": 2, "maxLength": 1000}, "top_k": {"type": "integer", "minimum": 1, "maximum": 10}}, "additionalProperties": False},
    {"type": "object", "required": ["evidence"], "properties": {"evidence": {"type": "array", "items": {"type": "object"}}}, "additionalProperties": False}, _knowledge_search,
))
register(ToolSpec(
    "data.merge_objects", "Merge objects", "Merge two JSON objects; right-hand values take precedence.", "workflow.data.write", "write",
    {"type": "object", "required": ["left", "right"], "properties": {"left": {"type": "object"}, "right": {"type": "object"}}, "additionalProperties": False},
    {"type": "object", "required": ["value"], "properties": {"value": {"type": "object"}}, "additionalProperties": False}, _merge_objects,
))
register(ToolSpec(
    "education.normalize_college", "Normalize college record", "Normalize institution fields while preserving source evidence.", "education.records.write", "write",
    {"type": "object", "required": ["record"], "properties": {"record": {"type": "object"}}, "additionalProperties": False},
    {"type": "object", "required": ["value"], "properties": {"value": {"type": "object", "required": ["institution_name", "evidence", "programs"]}}, "additionalProperties": False}, _normalize_college,
))


async def execute(slug: str, data: dict[str, Any], ctx: Any) -> dict[str, Any]:
    spec = TOOLS.get(slug)
    if spec is None:
        raise ApiError(403, "tool_not_allowed", f"Tool '{slug}' is not registered")
    if not ctx.tool_allowlist or slug not in ctx.tool_allowlist:
        raise ApiError(403, "tool_not_allowed", f"Tool '{slug}' is not allowed for this run")
    _validate(spec.input_schema, data, "tool_input_invalid")
    try:
        output = await asyncio.wait_for(spec.handler(data, ctx), timeout=spec.timeout_seconds)
    except TimeoutError as exc:
        raise ApiError(504, "tool_timeout", f"Tool '{slug}' exceeded its {spec.timeout_seconds}s timeout") from exc
    _validate(spec.output_schema, output, "tool_output_invalid")
    return output
