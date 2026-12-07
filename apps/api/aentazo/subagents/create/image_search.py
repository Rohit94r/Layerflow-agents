"""image_search: open-licence image candidates for every image slot of an article.

Per slot: Openverse then Wikimedia Commons (as configured), openly licensed only (CC0, public domain, CC BY,
CC BY-SA: never NC/ND or unknown when `require_open_license`), wide enough, fingerprinted with a perceptual hash
so near-duplicates are dropped, and never an image already chosen for an earlier slot. A slot with no usable
candidate is recorded in `no_image` with the reason, so nothing is silently missing."""

from __future__ import annotations

from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.platform.media import HAMMING_DUPLICATE, hamming, is_open, normalize_license, rank
from aentazo.services.fetcher import FetchError

PROVIDERS = ("openverse", "wikimedia")
MAX_PER_SLOT = 3
HASH_PER_SLOT = 4


def default_slots(item: FlowItem) -> list[dict[str, Any]]:
    query = str(item.data.get("keyword") or item.title or "").strip()[:120]
    return [{"slot": "hero", "after_heading": "", "query": query, "purpose": "Lead image"}] if query else []


def _near(a: str | None, b: str | None) -> bool:
    return bool(a and b) and hamming(a, b) <= HAMMING_DUPLICATE  # type: ignore[arg-type]


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    providers = [p for p in call.setting("image_providers", list(PROVIDERS)) if p in PROVIDERS] or list(PROVIDERS)
    min_width = int(call.setting("min_width", 600))
    require_open = bool(call.setting("require_open_license", True))

    async def search(item: FlowItem) -> FlowItem:
        slots = [s for s in item.data.get("image_slots") or [] if isinstance(s, dict) and s.get("slot")] or default_slots(item)
        item.data["image_slots"] = slots
        candidates: dict[str, list[dict[str, Any]]] = {}
        no_image: list[dict[str, Any]] = [n for n in item.data.get("no_image") or [] if isinstance(n, dict)]
        chosen_urls: set[str] = set()
        chosen_hashes: list[str] = []
        for slot in slots:
            await call.check_cancel()
            query = str(slot.get("query") or item.data.get("keyword") or item.title)[:120]
            found: list[dict[str, Any]] = []
            for provider in providers:
                try:
                    found += await call.tool("image.search", summary=lambda r: {"images": len(r)}, provider=provider, query=query, limit=8)
                except (FetchError, ValueError) as exc:
                    await call.log(f"{provider} search for '{query[:60]}' failed: {str(exc)[:120]}", "warn")
            rejected = {"licence": 0, "size": 0, "used": 0, "duplicate": 0}
            usable = []
            for m in found:
                m["license"] = normalize_license(m.get("license"))
                m["open_license"] = is_open(m["license"])
                if require_open and not m["open_license"]:
                    rejected["licence"] += 1
                    continue
                if m.get("width") and int(m["width"]) < min_width:
                    rejected["size"] += 1
                    continue
                if m["url"] in chosen_urls:
                    rejected["used"] += 1
                    continue
                usable.append(m)
            kept: list[dict[str, Any]] = []
            for m in rank(usable, prefer_open=True)[:HASH_PER_SLOT]:
                try:
                    h = await call.tool("image.hash", summary=lambda r: {"hash": r.get("hash")}, url=m.get("thumb_url") or m["url"])
                    m["hash"] = h.get("hash")
                except (FetchError, ValueError) as exc:
                    await call.log(f"Image not reachable, skipped: {m['url'][:80]} ({str(exc)[:80]})", "warn")
                    continue
                if any(_near(m.get("hash"), k) for k in chosen_hashes) or any(_near(m.get("hash"), k.get("hash")) for k in kept):
                    rejected["duplicate"] += 1
                    continue
                kept.append({k: v for k, v in m.items() if k != "bytes"})
                if len(kept) >= MAX_PER_SLOT:
                    break
            sid = str(slot["slot"])
            candidates[sid] = kept
            if kept:
                chosen_urls.add(kept[0]["url"])
                if kept[0].get("hash"):
                    chosen_hashes.append(kept[0]["hash"])
            else:
                why = ", ".join(f"{v} {k}" for k, v in rejected.items() if v)
                reason = ("no openly licensed image found" if require_open else "no usable image found") + f" for '{query}'" + \
                    (f" ({why} rejected)" if why else "")
                no_image = [n for n in no_image if n.get("slot") != sid] + [{"slot": sid, "no_image": True, "reason": reason}]
        item.data["image_candidates"] = candidates
        item.data["no_image"] = no_image
        filled = sum(1 for v in candidates.values() if v)
        await call.log(f"'{item.title[:60]}': candidates for {filled} of {len(slots)} slot(s)")
        return item

    return await call.for_each(items, search, label="Image search")
