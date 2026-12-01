"""live_verify: prove that what we published is really live — the URL answers 200 and its title, meta description,
canonical, Open Graph and JSON-LD match the metadata we stored, and the lead image answers 200.

item.data.verification = {url, http_status, passed, checked:[…], mismatches:[…], image_ok, checked_at}; a failed check
flags the item `verify_failed` (never a silent half-publish) and every check is saved to the live-checks dataset
(setting live_checks_dataset). Setting verify_wait_s (0–30) waits before checking (CDN / build delay)."""

from __future__ import annotations

import asyncio
from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.seo.verify import compare, expected_image
from aentazo.core.db import utcnow
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import RetryableError
from aentazo.services.fetcher import FetchError


def live_url_of(it: FlowItem) -> str | None:
    pub = it.data.get("publication") if isinstance(it.data.get("publication"), dict) else {}
    return pub.get("live_url") or it.data.get("live_url")


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    targets = [it for it in items if live_url_of(it)]
    if not targets:
        await call.log("No live URL to verify in this run")
        return items
    wait = max(0, min(30, int(call.setting("verify_wait_s", 0) or 0)))
    if wait:
        await call.log(f"Waiting {wait}s before checking the live pages")
        await asyncio.sleep(wait)

    stored: dict[str, dict[str, Any]] = {}
    if any(not isinstance(it.data.get("seo"), dict) for it in targets):
        stored = {c["id"]: c for c in await call.tool("content.list", summary=lambda r: {"items": len(r)}, limit=1000)}

    records = []
    passed_n = 0
    for it in targets:
        await call.check_cancel()
        url = live_url_of(it) or ""
        cid = it.content_id or it.data.get("content_id")
        seo = it.data.get("seo") if isinstance(it.data.get("seo"), dict) else ((stored.get(str(cid)) or {}).get("seo") or {})
        result: dict[str, Any] = {"url": url, "http_status": None, "passed": False, "checked": [], "mismatches": [], "image_ok": None,
                                  "checked_at": utcnow().isoformat()}
        try:
            res = await call.tool("web.fetch", summary=lambda r: {"status": r.status, "bytes": r.size}, url=url, robots=True)
        except (FetchError, RetryableError) as exc:
            result["http_status"] = getattr(exc, "status", None)
            result["mismatches"] = [f"live page not reachable: {str(exc)[:200]}"]
        else:
            result["http_status"] = res.status
            cmp = compare(res.text, res.final_url or url, seo)
            result["checked"], result["mismatches"], result["live"] = cmp["checked"], cmp["mismatches"], cmp["live"]
            if not seo:
                result["mismatches"].append("no stored SEO metadata to compare with (run the SEO Applier first)")
            image = expected_image(seo, cmp["live"].get("og_image") or it.image_url)
            if image:
                try:
                    await call.tool("image.hash", summary=lambda r: {"hash": r.get("hash")}, url=image)
                    result["image_ok"] = True
                except (FetchError, RetryableError, ValueError) as exc:
                    result["image_ok"] = False
                    result["mismatches"].append(f"image {image} does not load: {str(exc)[:120]}")
        result["passed"] = result["http_status"] == 200 and not result["mismatches"] and result["image_ok"] is not False
        it.data["verification"] = result
        if result["passed"]:
            passed_n += 1
        else:
            call.flag(it, "verify_failed")
            await call.log(f"Live check failed for {url}: {'; '.join(result['mismatches'])[:300]}", "warn")
        records.append(({"url": url, "content_id": str(cid) if cid else None, "http_status": result["http_status"],
                         "passed": result["passed"], "mismatches": result["mismatches"], "image_ok": result["image_ok"],
                         "checked_at": result["checked_at"]}, url))
    ds = str(call.setting("live_checks_dataset", "") or "")
    if ds and records:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ds, records=records)
    call.shared["report_facts"] = {**(call.shared.get("report_facts") or {}), "live_checks": len(targets), "live_checks_passed": passed_n}
    await call.log(f"{passed_n} of {len(targets)} live page(s) match the stored metadata")
    return items
