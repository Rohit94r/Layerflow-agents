"""Short Video Maker ("video_maker"): a vertical MP4 per article from the article's own title, headings and pictures on
the brand template, saved as a workspace asset linked to the article. Honest when FFmpeg is missing."""

from __future__ import annotations

import io
import shutil

import pytest
from sqlalchemy import select

from aentazo.core.db import session_factory
from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.models import WorkspaceAsset
from aentazo.platform.flow import FlowItem
from aentazo.seo import video
from tests.harness_helpers import agent_call, run_agent

KIT = {"name": "Acme Dental", "colors": {"primary": "#0e7490", "secondary": "#f59e0b"}, "fonts": {}, "logo": {}}
ARTICLE = "# Teeth whitening in Pune\n\nIntro.\n\n## What whitening costs\n\nText.\n\n## How long it lasts\n\nText.\n\n## FAQ\n\nQ."


def article(content_id: str | None = None) -> FlowItem:
    return FlowItem(title="Teeth whitening in Pune: costs and results", formats={"article": ARTICLE}, content_id=content_id,
                    data={"images": []})


def test_section_points_are_the_articles_own_headings():
    from aentazo.agents.seo.video_maker import section_points

    assert section_points(ARTICLE, 4) == ["What whitening costs", "How long it lasts"], "FAQ is housekeeping, not a key point"


def test_frames_use_the_brand_colour_and_only_given_words():
    from PIL import Image

    pngs = video.frames(title="Teeth whitening", points=["What it costs"], pictures=[], brand_kit=KIT, domain="acme.example")
    assert len(pngs) == 3, "title card + one point + end card"
    first = Image.open(io.BytesIO(pngs[0])).convert("RGB")
    assert first.size == (video.WIDTH, video.HEIGHT)
    r, g, b = first.getpixel((5, 5))
    assert (r, g, b) == (0x0e - 0x0e, 0x74 - 40, 0x90 - 40), "the canvas is a darker shade of the brand's primary colour"


async def test_test_run_builds_frames_but_stores_nothing(tenant):
    async with agent_call(tenant, "video_maker", config={}) as call:
        out = await run_agent(call, [article()])
    v = out[0].data["video"]
    assert v["made"] is False and v["frames"] == 4 and "Test run" in v["reason"]
    assert check_output(get_registry().get("video_maker"), out) == []
    async with session_factory()() as db:
        assert (await db.execute(select(WorkspaceAsset).where(WorkspaceAsset.kind == "generated_video"))).first() is None


async def test_unsaved_article_gets_an_honest_reason(tenant):
    async with agent_call(tenant, "video_maker", config={}, persist=True) as call:
        out = await run_agent(call, [article(None)])
    assert out[0].data["video"] == {"made": False, "reason": "The article was not saved, so there is nothing to attach a video to"}


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg is not installed on this machine")
async def test_real_video_is_encoded_and_saved_as_an_asset(tenant):
    async with agent_call(tenant, "video_maker", config={"seconds_per_frame": 1.5}, persist=True) as call:
        out = await run_agent(call, [article("11111111-1111-1111-1111-111111111111")])
    v = out[0].data["video"]
    assert v["made"] is True and v["url"].endswith(v["asset_id"])
    async with session_factory()() as db:
        row = (await db.execute(select(WorkspaceAsset).where(WorkspaceAsset.kind == "generated_video"))).scalar_one()
    assert row.content_type == "video/mp4" and row.data[4:8] == b"ftyp" and row.meta["content_id"] == "11111111-1111-1111-1111-111111111111"
    assert (row.width, row.height) == (1080, 1920)


async def test_missing_ffmpeg_is_reported_not_faked(tenant, monkeypatch):
    monkeypatch.setattr(video, "ffmpeg_path", lambda: None)
    async with agent_call(tenant, "video_maker", config={}, persist=True) as call:
        out = await run_agent(call, [article("22222222-2222-2222-2222-222222222222")])
    v = out[0].data["video"]
    assert v["made"] is False and "FFmpeg is not installed" in v["reason"]
