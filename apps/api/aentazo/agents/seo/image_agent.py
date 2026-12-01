"""Image Finder & Inserter (@self): the render check. Every inserted image must be there: a stored copy must exist
in the workspace media folder, any other image URL must answer with an image (downloaded through `image.hash`).
Also confirms every declared slot is either filled or listed with a reason. Results in data.image_check."""

from __future__ import annotations

from pathlib import Path

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.services.fetcher import FetchError


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    broken_total = 0

    async def check(item: FlowItem) -> FlowItem:
        nonlocal broken_total
        images = [i for i in item.data.get("images") or [] if isinstance(i, dict)]
        no_image = [n for n in item.data.get("no_image") or [] if isinstance(n, dict)]
        failed: list[dict[str, str]] = []
        checked = 0
        for img in images:
            if img.get("stored") and img.get("path"):
                p = Path(str(img["path"]))
                if p.is_file() and p.stat().st_size > 0:
                    checked += 1
                else:
                    failed.append({"url": str(img.get("url")), "reason": "the stored copy is missing"})
                continue
            if not call.persist:
                continue  # test run: images were not uploaded, nothing to check
            try:
                await call.tool("image.hash", summary=lambda r: {"hash": r.get("hash")}, url=str(img["url"]))
                checked += 1
            except (FetchError, ValueError) as exc:
                failed.append({"url": str(img.get("url")), "reason": str(exc)[:160]})
        slots = [str(s.get("slot")) for s in item.data.get("image_slots") or [] if isinstance(s, dict)]
        covered = {str(i.get("slot")) for i in images} | {str(n.get("slot")) for n in no_image if n.get("reason")}
        unaccounted = [s for s in slots if s not in covered]
        for s in unaccounted:
            no_image.append({"slot": s, "no_image": True, "reason": "slot was not processed"})
        item.data["no_image"] = no_image
        item.data["image_check"] = {"images": len(images), "checked": checked, "failed": failed, "empty_slots": len(no_image),
                                    "ok": not failed}
        if failed:
            broken_total += len(failed)
            call.flag(item, "image_broken")
        return item

    out = await call.for_each(items, check, label="Image check")
    await call.log(f"Image check: {sum(len(i.data.get('images') or []) for i in out)} image(s), {broken_total} broken")
    return out
