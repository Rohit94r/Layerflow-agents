"""URL discovery shared by the scraper and image agents: sitemaps (robots.txt `Sitemap:` lines, /sitemap.xml,
/sitemap_index.xml) and normalisation helpers. Everything goes through `call.tool()`."""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlsplit

from aentazo.harness.context import AgentCall
from aentazo.queue.jobs import RetryableError
from aentazo.services.canonical import canonicalize
from aentazo.services.fetcher import FetchError


def origin(url: str) -> str:
    s = url.strip()
    if "://" not in s:
        s = "https://" + s
    p = urlsplit(s)
    return f"{p.scheme}://{p.netloc}"


def host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


def key(url: str) -> str:
    """The identity of a page: canonical URL without a trailing slash."""
    return canonicalize(url).rstrip("/")


async def sitemap_urls(call: AgentCall, site: str, limit: int, *, same_host: bool = True) -> list[str]:
    """Page URLs of `site` from its sitemap (empty when it has none). Reading a sitemap is always polite: it is published
    for crawlers."""
    base = origin(site)
    candidates: list[str] = []
    try:
        robots = await call.tool("web.fetch", summary=lambda r: {"status": r.status}, url=urljoin(base, "/robots.txt"), robots=False,
                                 plain_text=True)
        candidates = [m.group(1).strip() for m in re.finditer(r"(?im)^\s*sitemap\s*:\s*(\S+)", robots.text or "")]
    except (FetchError, RetryableError):
        pass
    candidates += [urljoin(base, "/sitemap.xml"), urljoin(base, "/sitemap_index.xml")]
    for sm in list(dict.fromkeys(candidates)):
        try:
            urls = await call.tool("sitemap.read", summary=lambda r: {"urls": len(r)}, url=sm, limit=limit * 3)
        except (FetchError, RetryableError, ValueError):
            continue
        urls = [u for u in urls if u.startswith(("http://", "https://")) and (not same_host or host(u) == host(base))]
        if urls:
            return urls[:limit]
    return []
