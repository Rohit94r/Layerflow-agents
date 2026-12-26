"""Social Post Writer ("social_repurposer") as its team (@self → social_dispatch): posts written only from the article (no new numbers),
saved as variants of the same article, shared to the connected social channels only after approval and never to the website. No
channel → the posts stay saved and nothing is sent; no published article → nothing to write."""

from __future__ import annotations

import uuid

import pytest

from aentazo.core.db import session_factory
from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.models import ContentItem
from aentazo.platform.runtime import AwaitingApproval
from aentazo.services.text import numbers_in
from tests.agents.growth_helpers import article
from tests.agents.seo_team_helpers import SITE, run_team, team_context
from tests.web_fixtures import SENT

API = "/api/v1"
BODY = ("## Why fees differ\nBTech fees in Pune range widely because private colleges set their own fees. A student pays 180000 rupees a "
        "year at the colleges in this guide. Placement support differs as well, so compare it before you apply.\n\n## What to check\n"
        "Check the fee receipt, the hostel charges and the refund rules of each college before you pay anything.")


async def _variants(cid: str) -> dict[str, str]:
    async with session_factory()() as db:
        row = await db.get(ContentItem, uuid.UUID(cid))
        return {v["format"]: v["body"] for v in row.variants or []}


async def test_posts_are_grounded_saved_and_shared_only_after_approval(authed, tenant):
    r = await authed.post(f"{API}/connections", json={"name": "Team Slack", "kind": "slack",
                                                      "config": {"webhook_url": "https://hooks.slack.com/services/T0/B0/xyz"}})
    assert r.status_code == 200, r.text
    site = await authed.post(f"{API}/connections", json={"name": "Website", "kind": "webhook",
                                                         "config": {"url": "https://live.example.com/hook", "secret": "s3cret"}})
    assert site.status_code == 200
    cid = await article(tenant, "BTech fees in Pune", BODY, slug="btech-fees-pune", url=f"{SITE}/blog/btech-fees-pune")
    await article(tenant, "A draft", BODY, slug="a-draft", status="draft")
    before = len(SENT)
    async with team_context(tenant, "social_repurposer", persist=True) as (rctx, config):
        with pytest.raises(AwaitingApproval):
            await run_team(rctx, config)
        assert len(SENT) == before, "nothing is shared before a human approves"
        saved = await _variants(cid)
        assert {"article", "linkedin_post", "x_thread", "facebook_post", "newsletter"} <= set(saved)
        assert saved["article"] == BODY, "the article itself is never changed"
        assert numbers_in(" ".join(saved[f] for f in ("linkedin_post", "x_thread", "facebook_post", "newsletter"))) <= numbers_in(
            BODY + f" {SITE}/blog/btech-fees-pune"), "no number the article does not contain"
        assert f"{SITE}/blog/btech-fees-pune" in saved["linkedin_post"]

        rctx.step["approved"] = True
        out = await run_team(rctx, config)
    assert len(SENT) == before + 1 and SENT[-1].url.host == "hooks.slack.com", "shared to Slack, never to the website webhook"
    assert [o.data["content_id"] for o in out] == [cid], "drafts are never shared"
    assert out[0].data["source"] == "model" and out[0].data["publication"]["results"][0]["status"] == "published"
    assert check_output(get_registry().get("social_repurposer"), out) == []
    assert check_output(get_registry().get("social_dispatch"), out) == []


async def test_without_a_channel_posts_are_kept_and_without_articles_nothing_is_written(tenant):
    async with team_context(tenant, "social_repurposer", persist=True) as (rctx, config):
        assert await run_team(rctx, config) == []

    cid = await article(tenant, "BTech fees in Pune", BODY, slug="btech-fees-pune")
    before = len(SENT)
    async with team_context(tenant, "social_repurposer", config={"formats": ["linkedin_post"]}, persist=True) as (rctx, config):
        out = await run_team(rctx, config)
    assert len(SENT) == before
    assert set(out[0].data["posts"]) == {"linkedin_post"}
    assert "No social channel connected" in out[0].data["publication"]["note"]
    assert "linkedin_post" in await _variants(cid)
