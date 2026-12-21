"""enrich_company: fill what a lead's OWN website says about the company, from the home page and up to
max_pages_per_company - 1 contact-type pages (/contact, /contact-us, /about, /about-us, /team, /our-team, /leadership,
/management, /people, /staff, taken from same-site links in that priority order).

Reads (via web.fetch: robots.txt, per-domain rate limit and SSRF guard apply): schema.org Organization / LocalBusiness
JSON-LD (industry, numberOfEmployees, sameAs LinkedIn COMPANY page, email, telephone, city) and the page's mailto: / tel:
links. Business and role contacts only: personal LinkedIn profiles are never kept, noreply-type mailboxes are ignored.

Only EMPTY fields are filled (a value from a more direct source is never overwritten). Every field that was still empty
gets one attempt (step website): found, not_found (the site does not state it), error (site down / blocked) or skipped
(no website, or enrich_from_website off). Nothing is invented. Settings: enrich_from_website, max_pages_per_company."""

from __future__ import annotations

from aentazo.harness.context import AgentCall
from aentazo.leads.enrich import add_attempts, attempt, contact_links, ensure_lead_id, fill, is_empty, parse_company_facts
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import PermanentError, RetryableError
from aentazo.services.fetcher import FetchError

SOUGHT = ("email", "phone", "industry", "company_size", "linkedin_url", "city")


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    on = bool(call.setting("enrich_from_website", True))
    max_pages = max(1, int(call.setting("max_pages_per_company", 3)))
    cache = call.scratch.setdefault("html", {})
    enriched = failed = 0
    for it in items:
        ensure_lead_id(it)
        d = it.data
        todo = [f for f in SOUGHT if is_empty(d.get(f))]
        if not todo:
            continue
        site = str(d.get("website") or "").strip()
        if site and "://" not in site:
            site = "https://" + site
        if not on or not site:
            add_attempts(it, *(attempt(f, "website", "own_website", "skipped", source_url=site or None) for f in todo))
            continue
        await call.check_cancel()
        facts: dict[str, str] = {}
        sources: dict[str, str] = {}
        fetched_any, error = False, None
        queue = [site]
        read: list[str] = []
        while queue and len(read) < max_pages:
            url = queue.pop(0)
            if url in read:
                continue
            read.append(url)
            html = cache.get(url)
            if html is None:
                try:
                    res = await call.tool("web.fetch", summary=lambda r: {"status": r.status, "bytes": r.size}, url=url, robots=True)
                except (FetchError, RetryableError, PermanentError, ValueError) as exc:
                    error = str(exc)[:200]
                    continue
                html = res.text
                cache[url] = html
            fetched_any = True
            for k, v in parse_company_facts(html).items():
                if k not in facts:
                    facts[k], sources[k] = v, url
            if url == site:
                queue += contact_links(html, url, max_pages - 1)
        if not fetched_any:
            failed += 1
            add_attempts(it, *(attempt(f, "website", "own_website", "error", source_url=site) for f in todo))
            await call.log(f"Website {site} could not be read: {error}", "warn")
            continue
        enriched += 1
        for f in todo:
            if facts.get(f) and fill(d, f, facts[f]):
                add_attempts(it, attempt(f, "website", "own_website", "found", value=facts[f], source_url=sources[f]))
            else:
                add_attempts(it, attempt(f, "website", "own_website", "not_found", source_url=site))
        if facts.get("name") and (not d.get("name") or d.get("name_is_domain")):
            d["name"] = facts["name"]  # a prospect found from a post only had its domain as a name
            if d.pop("name_is_domain", None):
                d["company"] = facts["name"]
    await call.log(f"Website facts read for {enriched} lead(s); {failed} website(s) could not be read")
    return items
