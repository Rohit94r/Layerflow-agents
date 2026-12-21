"""rag_answer: answers only from brain.search snippets, cites sources, and says "no grounded answer" otherwise."""

from __future__ import annotations


from aentazo.brain import memory
from aentazo.core.db import session_factory
from aentazo.harness.contracts import check_output
from aentazo.platform.flow import FlowItem
from aentazo.providers.mock_tasks import harness_tasks
from aentazo.subagents.create.rag_answer import question_of
from tests.harness_helpers import agent_call, run_agent



async def _remember(tenant, *texts: str) -> None:
    async with session_factory()() as db:
        for t in texts:
            await memory.add(db, tenant.id, text=t)
        await db.commit()


def _lead(message: str) -> FlowItem:
    return FlowItem(title="Lead", data={"lead_id": "ld_1", "message": message})


async def test_rag_answer_cites_a_snippet(tenant):
    await _remember(tenant, "We offer onboarding support for new customers within two weeks of signing.")
    async with agent_call(tenant, "rag_answer", config={"rag_max_chunks": 3}) as call:
        out = await run_agent(call, [_lead("Do you offer onboarding support?"), FlowItem(title="no question", data={"message": "Call me"})])
    r = out[0].data["rag_answer"]
    assert r["answer"] and r["sources"] and "onboarding" in r["answer"].lower()
    assert "rag_answer" not in out[1].data
    assert call.rctx.model_calls == 1
    assert check_output(call.manifest, out) == []


async def test_rag_answer_without_memory_makes_no_model_call(tenant):
    async with agent_call(tenant, "rag_answer") as call:
        out = await run_agent(call, [_lead("Do you ship to Mars?")])
    assert out[0].data["rag_answer"] == {"answer": None, "reason": "no grounded answer"}
    assert call.rctx.model_calls == 0


async def test_rag_answer_rejects_ungrounded_numbers_and_sources(tenant, monkeypatch):
    await _remember(tenant, "Our onboarding support is included in every plan.")
    tasks = harness_tasks()
    for bad in ({"answer": "Onboarding costs 4999 dollars.", "sources": ["unknown-id"]},
                {"answer": "See https://evil.example/x for onboarding.", "sources": []}):
        monkeypatch.setitem(tasks, "leadgen_rag_answer", lambda c, bad=bad: bad)
        async with agent_call(tenant, "rag_answer") as call:
            out = await run_agent(call, [_lead("What does onboarding support cost?")])
        assert out[0].data["rag_answer"] == {"answer": None, "reason": "no grounded answer"}


def test_question_detection():
    assert question_of(_lead("Do you offer onboarding")) and question_of(_lead("Tell me more? Thanks"))
    assert question_of(_lead("Please call me tomorrow")) == ""
    assert question_of(FlowItem(title="t", text="What are your fees?")) == "What are your fees?"
