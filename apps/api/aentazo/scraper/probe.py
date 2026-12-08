"""Measure many images through the `image.probe` tool (headers only, never the image bytes), within a budget."""

from __future__ import annotations

from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.queue.jobs import RetryableError
from aentazo.services.fetcher import FetchError


async def probe_many(call: AgentCall, urls: list[str], limit: int) -> tuple[dict[str, dict[str, Any]], int]:
    """({url: probe result}, number of images not measured). Failures are logged and leave the image unmeasured."""
    out: dict[str, dict[str, Any]] = {}
    failed = 0
    for url in urls[:limit]:
        await call.check_cancel()
        try:
            res = await call.tool("image.probe", summary=lambda r: {"status": r.get("status"), "bytes": r.get("bytes")}, url=url)
        except (FetchError, RetryableError, ValueError) as exc:
            failed += 1
            await call.log(f"Image not measured: {url[:90]} ({str(exc)[:80]})", "warn")
            continue
        if res.get("blocked_by_robots"):
            failed += 1
            continue
        out[url] = res
    return out, max(0, len(urls) - limit) + failed
