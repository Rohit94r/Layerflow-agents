"""sitemap_read: discover the pages of a website — Sitemap: lines in robots.txt, else /sitemap.xml (and
/sitemap_index.xml), else the same-site links of the home page. Same site only, capped at `max_pages`.

Settings: site_url (else the workspace domain, else the first input URL), max_pages (50), start_from_input (false:
when true the input URL wins over the workspace domain — the onboarding agent reads a site that is not yet set up).
Output: the site's pages, one item each (title = url, data {url, discovered_via}), followed by the input items passed
through unchanged except data.passthrough = true (so page_fetch does not fetch them as site pages)."""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlsplit

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import RetryableError
from aentazo.services.canonical import canonicalize
from aentazo.services.fetcher import FetchError


def _origin(url: str) -> str:
    s = url.strip()
    if "://" not in s:
        s = "https://" + s
    parts = urlsplit(s)
    return f"{parts.scheme}://{parts.netloc}"


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


def start_url(call: AgentCall, items: list[FlowItem]) -> str | None:
    explicit = str(call.setting("site_url", "") or "").strip()
    inputs = [it.url for it in items if it.url]
    if explicit:
        return _origin(explicit)
    if call.setting("start_from_input", False) and inputs:
        return _origin(inputs[0])
    site = call.site_url()
    if site:
        return _origin(site)
    return _origin(inputs[0]) if inputs else None


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    site = start_url(call, items)
    if not site:
        raise ValueError("No website to read: set the site URL in the agent settings or run it with a URL")
    limit = max(1, int(call.setting("max_pages", 50)))
    host = _host(site)
    found: list[tuple[str, str]] = [(site + "/", "input")]
    sitemaps_used: list[str] = []

    # 1. Sitemap: lines in robots.txt (published for crawlers, so reading it is always polite)
    candidates: list[str] = []
    try:
        robots = await call.tool("web.fetch", summary=lambda r: {"status": r.status}, url=urljoin(site, "/robots.txt"), robots=False)
        candidates = [m.group(1).strip() for m in re.finditer(r"(?im)^\s*sitemap\s*:\s*(\S+)", robots.text or "")]
    except (FetchError, RetryableError) as exc:
        await call.log(f"No robots.txt ({exc})")
    candidates += [urljoin(site, "/sitemap.xml"), urljoin(site, "/sitemap_index.xml")]
    given = str(call.setting("sitemap_url", "") or "").strip()
    if given and _host(given) == host:
        candidates.insert(0, given)  # the sitemap the client named at onboarding is read first

    for sm in list(dict.fromkeys(candidates)):
        if len(found) > limit:
            break
        try:
            urls = await call.tool("sitemap.read", summary=lambda r: {"urls": len(r)}, url=sm, limit=limit * 3)
        except (FetchError, RetryableError, ValueError):
            continue
        same = [u for u in urls if _host(u) == host]
        if same:
            sitemaps_used.append(sm)
            found += [(u, "sitemap") for u in same]
            break

    # 2. Fallback: links of the home page
    if not sitemaps_used:
        try:
            home = await call.tool("web.fetch", summary=lambda r: {"status": r.status, "bytes": r.size}, url=site + "/", robots=True)
            call.scratch.setdefault("html", {})[site + "/"] = home.text
            call.scratch.setdefault("status", {})[site + "/"] = home.status
            links = await call.tool("links.collect", summary=lambda r: {"links": len(r)}, html=home.text,
                                    url=home.final_url or site + "/", same_site=True)
            found += [(u, "links") for u, _text in links if _host(u) == host]
        except (FetchError, RetryableError) as exc:
            await call.log(f"Could not read the home page {site}/: {exc}", "warn")

    seen: set[str] = set()
    out: list[FlowItem] = []
    for url, via in found:
        key = canonicalize(url).rstrip("/")
        if key in seen:
            continue
        seen.add(key)
        if len(out) >= limit:
            break
        out.append(FlowItem(title=url, url=url, data={"url": url, "discovered_via": via}))
    total_unique = len({canonicalize(u).rstrip("/") for u, _ in found})
    if total_unique > len(out):
        await call.log(f"{total_unique} page(s) found, the first {len(out)} kept (max_pages = {limit})", "warn")
    call.shared["sitemaps"] = sitemaps_used
    call.shared["sitemap_total"] = total_unique if sitemaps_used else None
    call.shared["site_url"] = site
    await call.log(f"{len(out)} page(s) on {host} via " + (", ".join(sitemaps_used) if sitemaps_used else "home page links"))
    for it in items:
        it.data["passthrough"] = True
    return out + list(items)
