"""The chat agent. The mock model (providers/mock_tasks/brain.py) picks one tool from the message, then replies with
the tool's result, so these tests prove the loop, the permissions and the storage, not the wording:
memory_search → reply; memory_add → pending memory; run_agent → a real queued run; every turn stored and searchable."""

from __future__ import annotations

from tests.conftest import login
from tests.harness_helpers import activate

API = "/api/v1"


async def test_chat_reads_memory_then_replies_and_the_turn_is_stored(authed):
    r = await authed.post(f"{API}/brain/memory", json={"scope": "workspace", "kind": "fact",
                                                        "text": "The admissions office closes at 6 pm on weekdays"})
    assert r.status_code == 200, r.text

    r = await authed.post(f"{API}/brain/chat", json={"message": "When does the admissions office close?", "scope": "workspace"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert [s["tool"] for s in out["steps"]] == ["memory_search"] and out["steps"][0]["ok"] is True
    assert "6 pm" in out["reply"] and out["actions"] == [], "the reply comes from the memory the tool found"

    detail = (await authed.get(f"{API}/brain/sessions/{out['session_id']}")).json()
    assert detail["session"]["id"] == out["session_id"] and detail["session"]["scope"] == "workspace"
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"], "tool rows are folded into the reply's steps"
    assert detail["messages"][1]["steps"][0]["tool"] == "memory_search" and detail["messages"][1]["content"] == out["reply"]

    hits = (await authed.get(f"{API}/brain/search", params={"q": "admissions office"})).json()["items"]
    assert hits and {h["session_id"] for h in hits} == {out["session_id"]} and all(h["snippet"] for h in hits)

    # A follow-up in the same session: "remember that …" makes the agent write a memory, which waits for a human.
    r = await authed.post(f"{API}/brain/chat", json={"message": "Remember that campus tours run on Saturdays", "session_id": out["session_id"]})
    assert r.status_code == 200, r.text
    follow = r.json()
    assert follow["session_id"] == out["session_id"] and [s["tool"] for s in follow["steps"]] == ["memory_add"]
    assert [a["kind"] for a in follow["actions"]] == ["memory_added"]
    pending = (await authed.get(f"{API}/brain/memory", params={"status": "pending"})).json()["items"]
    assert [(m["text"], m["source"]) for m in pending] == [("campus tours run on Saturdays", "agent")]

    sessions = (await authed.get(f"{API}/brain/sessions")).json()["items"]
    assert [s["id"] for s in sessions] == [out["session_id"]] and sessions[0]["message_count"] == 4


async def test_chat_starts_an_agent_run(authed):
    await activate(authed, "leads")
    r = await authed.post(f"{API}/brain/chat", json={"message": "Please run lead_scorer now", "scope": "room:leads"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert [s["tool"] for s in out["steps"]] == ["run_agent"] and out["steps"][0]["ok"] is True, out
    action = out["actions"][0]
    assert action["kind"] == "run_started" and action["link"].startswith("/runs/")
    run = (await authed.get(f"{API}/runs/{action['link'].rsplit('/', 1)[1]}")).json()
    assert run["status"] == "queued" and run["agent_id"], "the chat delegates through the normal run queue"


async def test_chat_tools_follow_the_users_role(client):
    c = await login(client, "reviewer@acme.example")  # an operator: may run agents, may not manage the brain
    assert (await c.post(f"{API}/brain/memory", json={"text": "Tours run on Saturdays"})).status_code == 403
    r = await c.post(f"{API}/brain/chat", json={"message": "Remember that tours run on Saturdays"})
    assert r.status_code == 200, r.text
    assert [s["tool"] for s in r.json()["steps"]] == ["memory_search"], "memory_add is not offered to a role without agents.manage"
    assert (await c.get(f"{API}/brain/memory", params={"status": "pending"})).json()["items"] == []
    assert (await c.post(f"{API}/brain/chat", json={"message": "hi", "scope": "team:seo"})).status_code == 422
