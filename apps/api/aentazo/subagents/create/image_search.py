"""image_search: the best fitting, free-to-use picture for every image slot of an article.

Per slot, in this order (seo/imagematch.py decides what "fits"):

1. **The client's own website** (the image library the Business Understanding step read): a real photo of the client's
   product, campus or shop whose alt text / file name / caption matches the slot. The exact brand match.
2. **Stock search** (only when the client switched `use_stock_photos` on; off by default) with up to 3 query variants (most specific first): Openverse and Wikimedia Commons (CC0, public
   domain, CC BY, CC BY-SA only when `require_open_license`), plus Pexels / Unsplash when their API key is set. Every
   candidate is scored against the slot's terms; below `min_relevance` it is rejected (a wrong picture is worse than
   none). Too narrow, already used or near-duplicate (perceptual hash) pictures are dropped too.
3. **Branded picture** (`brand_fallback`): when nothing fits, the slot gets the client's branded template (brand
   colours, font, logo, the section title), rendered by image_insert. Same template every time.

A slot with no candidate at all is recorded in `no_image` with the reason, so nothing is silently missing."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.platform.media import HAMMING_DUPLICATE, hamming, normalize_license
from aentazo.platform.tools import ToolNotAllowed
from aentazo.seo import imagematch
from aentazo.services.fetcher import FetchError

PROVIDERS = ("openverse", "wikimedia", "pexels", "unsplash")
MAX_PER_SLOT = 3
HASH_PER_SLOT = 4


def default_slots(item: FlowItem) -> list[dict[str, Any]]:
    query = str(item.data.get("keyword") or item.title or "").strip()[:120]
    return [{"slot": "hero", "after_heading": "", "query": query, "purpose": "Lead image"}] if query else []


def _near(a: str | None, b: str | None) -> bool:
    return bool(a and b) and hamming(a, b) <= HAMMING_DUPLICATE  # type: ignore[arg-type]


def configured_providers(wanted: list[str]) -> list[str]:
    """The sources to search: the chosen ones, plus Pexels / Unsplash automatically when their key is set."""
    from aentazo.core.config import get_settings

    s = get_settings()
    out = [p for p in wanted if p in PROVIDERS]
    keyed = {"pexels": bool(s.pexels_api_key), "unsplash": bool(s.unsplash_access_key)}
    out = [p for p in out if keyed.get(p, True)]
    for p, ok in keyed.items():
        if ok and p not in out:
            out.insert(0, p)  # licensed stock photos are usually the closest match after the client's own pictures
    return out or ["openverse", "wikimedia"]


def render_candidate(slot: dict[str, Any], item: FlowItem, kit: dict[str, Any] | None, site: str) -> dict[str, Any]:
    title = str(slot.get("after_heading") or "").strip() or item.title
    eyebrow = (str(item.title) if slot.get("after_heading") else str((kit or {}).get("name") or ""))[:60]
    return {"url": "", "source": "brand_template", "license": "Generated (brand template)", "open_license": True, "credit": None,
            "alt": title, "width": 1200, "height": 630, "relevance": 1.0,
            "render": {"title": title[:140], "eyebrow": eyebrow, "domain": urlsplit(site).hostname or ""}}


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    providers = configured_providers(list(call.setting("image_providers", ["openverse", "wikimedia"])))
    min_width = int(call.setting("min_width", 600))
    require_open = bool(call.setting("require_open_license", True))
    min_relevance = float(call.setting("min_relevance", 0.34))
    use_own = bool(call.setting("use_own_images", True))
    brand_fallback = bool(call.setting("brand_fallback", True))
    use_stock = bool(call.setting("use_stock_photos", False))
    profile: dict[str, Any] = {}
    try:
        profile = (await call.tool("workspace.profile", summary=lambda r: {"saved": bool(r.get("profile"))})).get("profile") or {}
    except ToolNotAllowed:
        profile = {}
    library = (profile.get("image_library") or []) if use_own else []
    kit = profile.get("brand_kit") or {}
    topics = [str(t) for t in profile.get("topics") or []]
    site = call.site_url() or str(profile.get("website") or "")
    stats = {"own": 0, "stock": 0, "brand": 0, "empty": 0}

    async def search(item: FlowItem) -> FlowItem:
        slots = [s for s in item.data.get("image_slots") or [] if isinstance(s, dict) and s.get("slot")] or default_slots(item)
        item.data["image_slots"] = slots
        candidates: dict[str, list[dict[str, Any]]] = {}
        no_image: list[dict[str, Any]] = [n for n in item.data.get("no_image") or [] if isinstance(n, dict)]
        chosen_urls: set[str] = set()
        chosen_hashes: list[str] = []
        keyword = str(item.data.get("keyword") or item.title)
        for slot in slots:
            await call.check_cancel()
            sid = str(slot["slot"])
            terms = imagematch.slot_terms(slot, keyword, topics)
            kept: list[dict[str, Any]] = imagematch.library_matches(library, terms, min_relevance=min_relevance, used=chosen_urls)[:MAX_PER_SLOT]
            rejected = {"licence": 0, "size": 0, "used": 0, "duplicate": 0, "off-topic": 0}
            if kept:
                stats["own"] += 1
            else:
                found: list[dict[str, Any]] = []
                for query in (imagematch.query_variants(slot, keyword, topics) or [str(slot.get("query") or keyword)[:120]]) if use_stock else []:
                    for provider in providers:
                        try:
                            found += await call.tool("image.search", summary=lambda r: {"images": len(r)}, provider=provider, query=query, limit=8)
                        except (FetchError, ValueError) as exc:
                            await call.log(f"{provider} search for '{query[:60]}' failed: {str(exc)[:120]}", "warn")
                    if any(imagematch.relevance(m, terms) >= min_relevance for m in found):
                        break  # the most specific query already found fitting pictures
                usable = []
                offtopic: list[dict[str, Any]] = []
                for m in found:
                    m["license"] = normalize_license(m.get("license"))
                    m["open_license"] = imagematch.allowed_license(m["license"], require_open=True)
                    if not imagematch.allowed_license(m["license"], require_open=require_open):
                        rejected["licence"] += 1
                        continue
                    if m.get("width") and int(m["width"]) < min_width:
                        rejected["size"] += 1
                        continue
                    if m["url"] in chosen_urls or any(u["url"] == m["url"] for u in usable):
                        rejected["used"] += 1
                        continue
                    m["relevance"] = imagematch.relevance(m, terms)
                    if m["relevance"] < min_relevance:
                        rejected["off-topic"] += 1
                        offtopic.append(m)
                        continue
                    usable.append(m)
                usable.sort(key=lambda m: -m["relevance"])
                # Second pass, only when nothing fit exactly: pictures that match half of what the slot asks for are
                # better than a template, and the page words around the client's own pictures count too.
                loose_pool: list[dict[str, Any]] = []
                if not usable:
                    kept = imagematch.library_matches(library, terms, min_relevance=max(0.12, min_relevance / 2), used=chosen_urls,
                                                      loose=True)[:MAX_PER_SLOT]
                    if kept:
                        stats["own"] += 1
                    else:
                        loose_pool = sorted((m for m in offtopic if m["relevance"] >= max(0.12, min_relevance / 2)), key=lambda m: -m["relevance"])
                for m in (usable + loose_pool)[: HASH_PER_SLOT * 2]:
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
                if kept:
                    stats["stock"] += 1
            if brand_fallback or not kept:
                # Every slot gets a picture: the branded template is the last resort and the safety net when an upload fails.
                kept.append(render_candidate(slot, item, kit, site))
            candidates[sid] = kept
            if kept and kept[0].get("url"):
                chosen_urls.add(kept[0]["url"])
                if kept[0].get("hash"):
                    chosen_hashes.append(kept[0]["hash"])
            if kept and kept[0].get("source") == "brand_template":
                stats["brand"] += 1
            if not kept:
                stats["empty"] += 1
                why = ", ".join(f"{v} {k}" for k, v in rejected.items() if v)
                reason = ("no fitting free-to-use image found" if require_open else "no fitting image found") + \
                    f" for '{' '.join(terms) or keyword}'" + (f" ({why} rejected)" if why else "")
                no_image = [n for n in no_image if n.get("slot") != sid] + [{"slot": sid, "no_image": True, "reason": reason}]
            else:
                no_image = [n for n in no_image if n.get("slot") != sid]
        item.data["image_candidates"] = candidates
        item.data["no_image"] = no_image
        filled = sum(1 for v in candidates.values() if v)
        await call.log(f"'{item.title[:60]}': pictures for {filled} of {len(slots)} slot(s)")
        return item

    out = await call.for_each(items, search, label="Image search")
    await call.log(f"Image search: {stats['own']} slot(s) with your own photo, {stats['stock']} with a matching stock photo, "
                   f"{stats['brand']} with your branded picture, {stats['empty']} empty")
    return out
