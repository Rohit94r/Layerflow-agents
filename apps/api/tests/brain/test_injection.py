"""The brain reaches the agents: the system prompt of a harness AgentCall carries the workspace memory (workspace, room
and agent scopes, active entries only) and the skills attached to its primary agent."""

from __future__ import annotations

from aentazo.brain import memory as mem
from aentazo.brain import skills as sk
from aentazo.core.db import session_factory
from tests.harness_helpers import agent_call


async def test_system_prompt_carries_memory_and_skills(tenant):
    async with session_factory()() as db:
        await mem.add(db, tenant.id, text="Write in formal British English", scope="workspace", kind="preference", source="user")
        await mem.add(db, tenant.id, text="Link every city page to its state hub", scope="room:seo", kind="lesson", source="user")
        await mem.add(db, tenant.id, text="Always show fees with the academic year", scope="agent:blog_writer", kind="preference",
                      source="user")
        await mem.add(db, tenant.id, text="Never mention scholarships", scope="agent:blog_writer", source="agent",
                      tenant_settings=tenant.settings)  # pending: an agent's write waits for a human
        await mem.add(db, tenant.id, text="Score walk-ins as cold", scope="agent:lead_scorer", source="user")  # another agent
        await sk.create(db, tenant.id, name="fee-tables", title="Fee tables", body="Put fees in a table: course, year, amount.",
                        agents=["blog_writer"], source="user")
        await db.commit()

    async with agent_call(tenant, "section_write", primary="blog_writer") as call:
        prompt = await call.system_prompt()
    assert "WORKSPACE MEMORY" in prompt
    for text in ("Write in formal British English", "Link every city page to its state hub", "Always show fees with the academic year"):
        assert text in prompt
    assert "Never mention scholarships" not in prompt, "pending memories are not used until a human approves them"
    assert "Score walk-ins as cold" not in prompt, "another agent's memory stays with that agent"
    assert "SKILLS FOR THIS AGENT" in prompt and "Put fees in a table: course, year, amount." in prompt
    assert 0 < prompt.index("WORKSPACE MEMORY") < prompt.index("SKILLS FOR THIS AGENT"), "the agent's own prompt first, then memory, then skills"

    async with agent_call(tenant, "lead_scorer") as other:
        other_prompt = await other.system_prompt()
    assert "Score walk-ins as cold" in other_prompt and "Write in formal British English" in other_prompt
    assert "SKILLS FOR THIS AGENT" not in other_prompt and "Always show fees" not in other_prompt


async def test_empty_brain_leaves_the_prompt_unchanged(tenant):
    async with agent_call(tenant, "section_write", primary="blog_writer") as call:
        prompt = await call.system_prompt()
    assert "WORKSPACE MEMORY" not in prompt and "SKILLS FOR THIS AGENT" not in prompt and prompt.strip()
