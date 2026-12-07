"""code_patch_build: a Next.js metadata diff from the SEO block — dry run first, never applied without a human
approving that exact diff, then a pull request through the GitHub REST API connection. Without a repository it only
prepares a snippet."""

from __future__ import annotations

import pytest

from aentazo.harness.contracts import check_output
from aentazo.core.db import session_factory
from aentazo.models import Connection
from aentazo.platform.runtime import AwaitingApproval
from tests.agents.seo_create_helpers import article_item
from tests.fixtures import seo_create as gh
from tests.harness_helpers import agent_call, run_agent


async def _github_connection(tenant) -> str:
    async with session_factory()() as db:
        conn = Connection(tenant_id=tenant.id, name="GitHub (site repo)", kind="rest_api", config={"base_url": "https://api.github.com"})
        db.add(conn)
        await db.commit()
        return str(conn.id)


def _repo_config(conn_id: str) -> dict:
    return {"repo_connection": [conn_id], "repo": gh.REPO, "repo_branch": "main", "page_path_pattern": "app/blog/{slug}/page.tsx"}


async def test_without_a_repository_only_a_snippet_is_prepared(tenant):
    gh.GITHUB_CALLS.clear()
    async with agent_call(tenant, "code_patch_build", config={}) as call:
        out = await run_agent(call, [article_item()])
    patch = out[0].data["patch"]
    assert patch["status"] == "suggestion" and "export const metadata" in patch["snippet"]
    assert "BTech Colleges in Pune: Fees, Placements and Ranks" in patch["snippet"]
    assert gh.GITHUB_CALLS == []
    assert check_output(call.manifest, out) == []


async def test_dry_run_diff_from_the_live_page_file(tenant):
    gh.GITHUB_CALLS.clear()
    conn_id = await _github_connection(tenant)
    async with agent_call(tenant, "code_patch_build", config=_repo_config(conn_id)) as call:
        out = await run_agent(call, [article_item()])
    patch = out[0].data["patch"]
    assert patch["status"] == "dry_run" and patch["files"] == [gh.PAGE_PATH] and patch["pr_url"] is None
    assert '+  title: "BTech Colleges in Pune: Fees, Placements and Ranks",' in patch["diff"]
    assert '-  title: "Old title",' in patch["diff"] and '+  title: "Old title",' in patch["rollback_diff"]
    assert '+import type { Metadata } from "next";' in patch["diff"]
    assert patch["diff_hash"] and call.shared["code_patch"]["diff_hash"] == patch["diff_hash"]
    assert gh.calls("POST", "/pulls") == [] and gh.calls("PUT", "/contents/") == [], "a test run never touches the repository"
    assert check_output(call.manifest, out) == []


async def test_nothing_is_applied_without_approval_then_a_pull_request_after(tenant):
    gh.GITHUB_CALLS.clear()
    conn_id = await _github_connection(tenant)
    step: dict = {}
    shared: dict = {}
    async with agent_call(tenant, "code_patch_build", config=_repo_config(conn_id), persist=True, step=step, shared=shared) as call:
        with pytest.raises(AwaitingApproval) as waiting:
            await run_agent(call, [article_item()])
    assert "pull request" in (waiting.value.reason or "")
    assert gh.calls("POST", "/git/refs") == [] and gh.calls("PUT", "/contents/") == [] and gh.calls("POST", "/pulls") == []

    step["approved"] = True  # a human approved this exact diff in the dashboard
    async with agent_call(tenant, "code_patch_build", config=_repo_config(conn_id), persist=True, step=step, shared=shared) as call:
        out = await run_agent(call, [article_item()])
    patch = out[0].data["patch"]
    assert patch["status"] == "applied" and patch["pr_url"] == f"https://github.com/{gh.REPO}/pull/7"
    assert len(gh.calls("POST", "/pulls")) == 1 and len(gh.calls("PUT", f"/contents/{gh.PAGE_PATH}")) == 1
    assert check_output(call.manifest, out) == []
