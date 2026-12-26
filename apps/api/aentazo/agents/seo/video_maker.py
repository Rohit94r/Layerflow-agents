"""Short Video Maker (@self): one short vertical branded video per finished article.

Words come only from the article (its title and its own section headings), pictures only from the article's images
(the client's site photos or branded pictures placed by the Image Finder), colours, font and logo only from the brand
kit read from the client's website. The video is saved as a workspace asset linked to the article and the run. When
FFmpeg is missing or an article was not saved, the item says so (`data.video.made = false` with the reason) instead of
pretending a video exists."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.platform.tools import ToolNotAllowed

HEADING = re.compile(r"^#{2,3}\s+(.+?)\s*#*\s*$", re.M)
SKIP_HEADINGS = re.compile(r"^(faq|frequently asked|sources?|references?|conclusion|summary|table of contents)\b", re.I)


def section_points(markdown: str, limit: int) -> list[str]:
    """The article's own section headings (h2/h3), minus housekeeping ones (FAQ, sources, conclusion)."""
    out: list[str] = []
    for m in HEADING.finditer(markdown or ""):
        text = re.sub(r"[*_`\[\]]", "", m.group(1)).strip()
        if text and not SKIP_HEADINGS.match(text) and text not in out:
            out.append(text[:120])
        if len(out) >= limit:
            break
    return out


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    from aentazo.seo.video import VideoError

    max_videos = int(call.setting("max_videos", 3))
    max_points = int(call.setting("max_points", 4))
    seconds = float(call.setting("seconds_per_frame", 2.5))
    profile: dict[str, Any] = {}
    try:
        profile = (await call.tool("workspace.profile", summary=lambda r: {"saved": bool(r.get("profile"))})).get("profile") or {}
    except ToolNotAllowed:
        profile = {}
    kit = dict(profile.get("brand_kit") or {})
    kit.setdefault("name", profile.get("brand"))
    site = call.site_url() or str(profile.get("website") or "")
    domain = (urlsplit(site).hostname or "").removeprefix("www.")
    made = 0
    for n, item in enumerate(items):
        await call.check_cancel()
        if n >= max_videos:
            item.data["video"] = {"made": False, "reason": f"Only {max_videos} video(s) per run (setting)"}
            continue
        if call.persist and not item.content_id:
            item.data["video"] = {"made": False, "reason": "The article was not saved, so there is nothing to attach a video to"}
            continue
        article = (item.formats or {}).get("article") or item.text or ""
        images = [str(i["url"]) for i in item.data.get("images") or [] if isinstance(i, dict) and i.get("url")]
        try:
            res = await call.tool("video.render", summary=lambda r: {"frames": r.get("frames"), "bytes": r.get("bytes")},
                                  title=str(item.title)[:140], points=section_points(article, max_points), image_urls=images[:3],
                                  brand_kit=kit, domain=domain, content_id=item.content_id, seconds_per_frame=seconds)
        except (VideoError, ValueError) as exc:
            item.data["video"] = {"made": False, "reason": str(exc)[:300]}
            await call.log(f"No video for '{str(item.title)[:60]}': {str(exc)[:200]}", "warn")
            continue
        if res.get("dry_run"):
            item.data["video"] = {"made": False, "reason": "Test run: frames built, nothing encoded or saved", "seconds": res["seconds"],
                                  "frames": res["frames"]}
            continue
        made += 1
        item.data["video"] = {"made": True, "asset_id": res["asset_id"], "url": res["url"], "seconds": res["seconds"], "frames": res["frames"]}
    reasons = sorted({str(i.data["video"].get("reason")) for i in items if not i.data.get("video", {}).get("made")})
    note = f"Short videos: {made} made from {len(items)} article(s)" + (f". Not made: {'; '.join(reasons[:3])}" if reasons and items else "")
    if not items:
        note = "Short videos: no new article in this run, so no video"
    call.notes.append(note)
    call.output("report", note)
    await call.log(note)
    return items
