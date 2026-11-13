"""image_finder: find a permitted lead image for each item from its own page (og:image, JSON-LD, page images)
using the newsroom's image policy, with dimensions and a publisher credit. Never generates or hotlinks blind."""

from __future__ import annotations

from typing import Any

from app.platform.flow import FlowItem
from app.platform.tools import invoke
from app.services.fetcher import FetchError


async def run(ctx, cfg: dict[str, Any], items: list[FlowItem]) -> list[FlowItem]:
    min_width = int(cfg.get("min_width", 600))
    found = 0
    for item in items:
        await ctx.check_cancel()
        if item.image_url and not cfg.get("replace_existing"):
            continue
        if not item.url:
            continue
        try:
            img = await invoke(ctx, "image.discover", summary=lambda r: {"found": bool(r)}, url=item.url)
        except FetchError as exc:
            await ctx.log(f"No image for '{item.title[:60]}': {exc}", "warn")
            continue
        if not img or (img.get("width") and img["width"] < min_width):
            continue
        item.image_url = img["url"]
        item.data["image"] = img
        found += 1
    await ctx.log(f"Lead images found for {found} of {len(items)} item(s)")
    return items
