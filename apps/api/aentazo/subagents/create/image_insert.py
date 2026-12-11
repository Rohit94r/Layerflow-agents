"""image_insert: puts the chosen image of every slot into the article and stores it.

Each image is copied into the workspace media folder (`image.upload`, so the page never hot-links a third-party
server; a test run keeps the source URL), inserted as `![alt](url "credit · licence")` after its declared heading
(the hero right under the H1), and recorded in data.images with slot, alt, credit, licence and source. A slot
whose upload fails falls back to its next candidate; a slot left empty is listed in data.no_image with a reason."""

from __future__ import annotations

import re
from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.platform.media import media
from aentazo.platform.tools import ToolNotAllowed
from aentazo.services.fetcher import FetchError


def credit_line(m: dict[str, Any]) -> str:
    parts = [str(m.get("credit") or "").strip(), str(m.get("license") or "").strip()]
    return " · ".join(p for p in parts if p).replace('"', "'")


def image_markdown(m: dict[str, Any]) -> str:
    alt = str(m.get("alt") or "").replace("]", ")").replace("[", "(")
    title = credit_line(m)
    return f'![{alt}]({m["url"]} "{title}")' if title else f"![{alt}]({m['url']})"


def insert_after(md: str, heading: str, block: str) -> str:
    """Insert `block` as its own paragraph after the line of `## heading` (any level); the hero (empty heading)
    goes right after the H1. Unknown headings go before the first section."""
    lines = md.split("\n")
    target = None
    if heading:
        want = heading.strip().lower()
        target = next((i for i, ln in enumerate(lines) if re.match(r"^#{2,6}\s", ln) and ln.lstrip("#").strip().lower() == want), None)
    if target is None and not heading:
        target = next((i for i, ln in enumerate(lines) if re.match(r"^#\s", ln)), None)
    if target is None:
        first_h2 = next((i for i, ln in enumerate(lines) if re.match(r"^##\s", ln)), None)
        if first_h2 is None:
            return md.rstrip("\n") + "\n\n" + block + "\n"
        lines[first_h2:first_h2] = [block, ""]
        return "\n".join(lines)
    lines[target + 1 : target + 1] = ["", block]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines))


MATCH = {"own_site": "your own photo", "brand_template": "branded picture", "pexels": "stock photo", "unsplash": "stock photo",
         "openverse": "open-licence photo", "wikimedia": "open-licence photo"}


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    inserted = empty = 0
    kit: dict[str, Any] = {}
    if any(c.get("render") for it in items for cs in (it.data.get("image_candidates") or {}).values() for c in cs or []):
        try:
            prof = (await call.tool("workspace.profile", summary=lambda r: {"saved": bool(r.get("profile"))})).get("profile") or {}
            kit = prof.get("brand_kit") or {}
        except ToolNotAllowed:
            kit = {}

    async def place(item: FlowItem) -> FlowItem:
        nonlocal inserted, empty
        md = item.formats.get("article") or ""
        slots = [s for s in item.data.get("image_slots") or [] if isinstance(s, dict) and s.get("slot")]
        candidates: dict[str, list[dict[str, Any]]] = item.data.get("image_candidates") or {}
        no_image = {str(n.get("slot")): n for n in item.data.get("no_image") or [] if isinstance(n, dict) and n.get("slot")}
        images: list[dict[str, Any]] = []
        for slot in slots:
            sid = str(slot["slot"])
            placed = None
            last_error = None
            for cand in candidates.get(sid) or []:
                if md and cand.get("url") and f"]({cand['url']}" in md:
                    continue  # already in the article (a resumed run)
                try:
                    if cand.get("render"):
                        up = await call.tool("image.render", summary=lambda r: {"bytes": r.get("bytes"), "font": r.get("font")},
                                             brand_kit=kit, **cand["render"])
                        up["url"] = up.get("url") or f"brand-template:{up.get('sha256', '')[:16]}"
                        cand = {**cand, "url": up["url"]}
                    else:
                        up = await call.tool("image.upload", summary=lambda r: {"bytes": r.get("bytes"), "dry_run": r.get("dry_run", False)},
                                             url=cand["url"], alt=cand.get("alt"), credit=cand.get("credit"), license=cand.get("license"))
                except (FetchError, ValueError, ToolNotAllowed) as exc:
                    last_error = str(exc)[:160]
                    await call.log(f"Upload failed for {cand['url'][:80]}: {last_error}", "warn")
                    continue
                stored = up.get("url") or cand["url"]
                record = media(stored, source=str(cand.get("source") or "upload"), page_url=cand.get("page_url"),
                               thumb_url=cand.get("thumb_url"), license=cand.get("license"), license_url=cand.get("license_url"),
                               credit=cand.get("credit"), width=cand.get("width"), height=cand.get("height"), alt=cand.get("alt"))
                record.update({"slot": sid, "source_url": cand["url"], "hash": cand.get("hash"), "stored": not up.get("dry_run", False),
                               "path": up.get("path"), "sha256": up.get("sha256"), "after_heading": slot.get("after_heading") or "",
                               "relevance": cand.get("relevance"), "match": MATCH.get(str(cand.get("source")), "stock photo")})
                if cand.get("render"):
                    record["font"] = up.get("font")
                placed = record
                break
            if placed is None:
                reason = (no_image.get(sid) or {}).get("reason") or (f"upload failed: {last_error}" if last_error else "no candidate image")
                no_image[sid] = {"slot": sid, "no_image": True, "reason": reason}
                empty += 1
                continue
            no_image.pop(sid, None)
            if md and not str(placed["url"]).startswith("brand-template:"):  # a test run renders nothing to link to
                md = insert_after(md, str(slot.get("after_heading") or ""), image_markdown(placed))
            images.append(placed)
            inserted += 1
        if md:
            item.formats["article"] = md
        item.data["images"] = images
        item.data["no_image"] = list(no_image.values())
        hero = next((i for i in images if i["slot"] == "hero"), images[0] if images else None)
        if hero:
            item.image_url = hero["url"]
        await call.tool("content.save", item=item, summary=lambda cid: {"content_id": cid})
        return item

    out = await call.for_each(items, place, label="Image insert")
    await call.log(f"Images inserted: {inserted}; empty slots: {empty}")
    return out
