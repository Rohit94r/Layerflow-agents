"""Tiny runners for harness tests (synthetic agents in a temporary registry). CALLS records which ran, in order."""

from __future__ import annotations

from pydantic import BaseModel

from aentazo.platform.flow import FlowItem

CALLS: list[str] = []


class Category(BaseModel):
    category: str


async def collect(call, items):
    CALLS.append(call.manifest.key)
    await call.tool("content.list", limit=5)
    return [*items, FlowItem(title=f"from {call.manifest.key}", data={"n": len(items)})]


async def think(call, items):
    CALLS.append(call.manifest.key)
    out = await call.model(task="categorize", prompt="Pick a category", schema=Category,
                           context={"categories": ["Alpha", "Beta"], "text": "beta"})
    for it in items:
        it.data["category"] = out.category
    return items


async def double_tool(call, items):
    CALLS.append(call.manifest.key)
    await call.tool("content.list", limit=1)
    await call.tool("content.list", limit=1)
    return items


async def forbidden(call, items):
    CALLS.append(call.manifest.key)
    await call.tool("web.fetch", url="https://site.example.com/")
    return items


async def gate(call, items):
    CALLS.append(call.manifest.key)
    if await call.gate("publish", pending=len(items), what="publish the items"):
        for it in items:
            it.data["published"] = True
    return items


async def gate_notify(call, items):
    CALLS.append(call.manifest.key)
    if await call.gate("notify", pending=len(items), what="notify the team"):
        for it in items:
            it.data["notified"] = True
    return items


async def boom(call, items):
    CALLS.append(call.manifest.key)
    raise ValueError("boom")


async def lead(call, items):
    CALLS.append(call.manifest.key)
    for it in items:
        it.data["lead_saw"] = len(items)
    return items


async def bad_contract(call, items):
    CALLS.append(call.manifest.key)
    return [FlowItem(title="x", data={"wrong": 1})]
