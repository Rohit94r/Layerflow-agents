"""Publisher & Verifier (publisher_verifier) as its team: publish_dispatch → live_verify → report_summarize.
Nothing goes out before approval; after approval the approved item is published through a signed webhook and the
live page is verified against the stored metadata (title, meta, canonical, Open Graph, JSON-LD, image 200)."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.core.db import session_factory
from aentazo.models import ContentItem
from aentazo.platform.flow import FlowItem
from aentazo.platform.runtime import AwaitingApproval
from tests.agents.ops_helpers import content_row, webhook_to_live
from tests.agents.seo_team_helpers import run_team, team_context
from tests.fixtures.ops import HERO, HOOK_INBOX, LIVE

SLUG = "pune-btech-colleges-guide"
SEO = {
    "title_tag": "B.Tech colleges in Pune: fees, placements, exams",
    "meta_description": "A guide to B.Tech colleges in Pune with fees, placement rates and the entrance exams each campus accepts.",
    "slug": SLUG,
    "canonical_url": f"{LIVE}/blog/{SLUG}",
    "og": {"title": "B.Tech colleges in Pune: fees, placements, exams",
           "description": "A guide to B.Tech colleges in Pune with fees, placement rates and the entrance exams each campus accepts.",
           "image": HERO, "url": f"{LIVE}/blog/{SLUG}", "type": "article"},
    "json_ld": [{"@context": "https://schema.org", "@type": "Article", "headline": "B.Tech colleges in Pune"}],
}


async def test_publish_after_approval_then_verify_the_live_page(authed, tenant):
    conn = await webhook_to_live(authed)
    cid = await content_row(tenant, title="B.Tech colleges in Pune", slug=SLUG, status="approved", seo=SEO, image_url=HERO)
    item = FlowItem(title="B.Tech colleges in Pune", content_id=cid, data={"seo": SEO})
    before = len(HOOK_INBOX)
    async with team_context(tenant, "publisher_verifier", config={"connections": [conn]}, persist=True) as (rctx, config):
        with pytest.raises(AwaitingApproval):
            await run_team(rctx, config, [item])
        assert len(HOOK_INBOX) == before, "nothing is published before a human approves"
        assert rctx.step["team"]["awaiting"] == "publish_dispatch" and rctx.step["substeps"][0]["status"] == "awaiting_approval"

        rctx.step["approved"] = True
        out = await run_team(rctx, config, [item])

    assert len(HOOK_INBOX) == before + 1
    hook = HOOK_INBOX[-1]
    assert hook.headers["x-aentazo-signature"].startswith("sha256=")
    data = out[0].data
    assert data["publication"]["live_url"] == f"{LIVE}/blog/{SLUG}"
    v = data["verification"]
    assert v["passed"] is True and v["http_status"] == 200 and v["image_ok"] is True and v["mismatches"] == []
    assert "Live verification: 1 of 1 passed" in rctx.outputs["report"]
    assert [s["status"] for s in rctx.step["substeps"]] == ["succeeded", "succeeded", "succeeded"]
    async with session_factory()() as db:
        row = (await db.execute(select(ContentItem).where(ContentItem.slug == SLUG))).scalar_one()
    assert row.status == "published" and row.publications[0]["url"] == f"{LIVE}/blog/{SLUG}"
    assert check_output(get_registry().get("publisher_verifier"), out) == []


async def test_unapproved_draft_is_never_published(authed, tenant):
    conn = await webhook_to_live(authed)
    cid = await content_row(tenant, title="Draft nobody approved", slug="draft-nobody-approved", status="draft", seo=SEO)
    before = len(HOOK_INBOX)
    async with team_context(tenant, "publisher_verifier", config={"connections": [conn]}, persist=True) as (rctx, config):
        rctx.step["approved"] = True  # the run was approved, but this draft itself was not
        out = await run_team(rctx, config, [FlowItem(title="Draft nobody approved", content_id=cid, data={"seo": SEO})])
    assert len(HOOK_INBOX) == before and "not_published" in out[0].flags
