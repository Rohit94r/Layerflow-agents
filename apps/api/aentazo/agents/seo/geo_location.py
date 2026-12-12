"""Location & Geo SEO Manager (@self step): sitemap_read → @self.

End to end for city pages, all rules (seo/geopages.py), no model:
1. finds every city page in the sitemap and learns the site's own city-URL pattern ("/locations/{city}");
2. reads each city page and checks its local SEO (city in title / H1 / meta, LocalBusiness or Service JSON-LD,
   NAP phone consistency, map or geo, breadcrumb, length, freshness, noindex, canonical) and flags pages that are
   copies of each other (doorway risk);
3. decides the target cities: the ones the client named (settings, onboarding), the ones it already has pages for,
   the ones its site mentions, and, for a local business, the big cities of its own state and the metros;
4. plans every missing city page (URL, title, meta, H1, outline, JSON-LD) behind the doorway guard: READY only with a
   real presence or the client's confirmation, else an "opportunity" that says what unlocks it;
5. writes sitemap-locations.xml with <lastmod> timestamps and one fix-it prompt for the client's coding agent.

A business that is not city-based (SaaS, shop, blog) and named no cities skips the step with the reason; never fails."""

from __future__ import annotations

from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.platform.tools import ToolNotAllowed
from aentazo.queue.jobs import RetryableError
from aentazo.seo import geopages
from aentazo.seo.cities import by_slug, display_name, normalise_city
from aentazo.services.fetcher import FetchError


def _list(value: Any) -> list[str]:
    if isinstance(value, str):
        value = value.replace(",", "\n").splitlines()
    return [str(v).strip() for v in value or [] if str(v).strip()]


def home_state(kit: dict[str, Any], profile_cities: list[str]) -> str | None:
    adr = ((kit or {}).get("contacts") or {}).get("address") or {}
    known = by_slug()
    if adr.get("addressRegion"):
        region = str(adr["addressRegion"]).strip().lower()
        for c in known.values():
            if c.state.lower() == region:
                return c.state
    loc = normalise_city(str(adr.get("addressLocality") or ""))
    if loc in known:
        return known[loc].state
    text = str(adr.get("text") or "").lower()
    for c in known.values():
        if any(n in text for n in c.names() if len(n) > 3):
            return c.state
    return known[profile_cities[0]].state if profile_cities and profile_cities[0] in known else None


def report(site: str, pattern: str, checks: list[dict[str, Any]], plans: list[dict[str, Any]]) -> str:
    ready = [p for p in plans if p["status"] == "ready"]
    opp = [p for p in plans if p["status"] != "ready"]
    lines = ["# Location pages", "",
             f"{len(checks)} city page(s) live · {len(ready)} new page(s) ready to build · {len(opp)} more city(ies) waiting for "
             f"your confirmation. City URL pattern: `{pattern}`.", ""]
    if checks:
        lines += ["## Your city pages", "", "| City | Page | Score | Top fix |", "| --- | --- | --- | --- |"]
        for c in sorted(checks, key=lambda c: c["score"]):
            top = c["findings"][0]["fix"] if c["findings"] else "Nothing to fix"
            lines.append(f"| {display_name(c['city'])} | {c['url']} | {c['score']}/100 | {top} |")
        lines.append("")
    if ready:
        lines += ["## New city pages to build", ""]
        for p in ready:
            lines.append(f"- **{p['city_name']}** → `{p['url']}`: {p['title']} ({p['reason']})")
        lines.append("")
    if opp:
        lines += ["## Cities you could add", ""]
        for p in opp:
            lines.append(f"- {p['city_name']} ({p['reason']}): {'; '.join(p['missing'])}")
        lines.append("")
    lines.append("Pages are only planned where the business really serves the city: the same text with the city swapped is a "
                 "doorway page that search engines penalise.")
    return "\n".join(lines)


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    urls = list(dict.fromkeys(it.url for it in items if it.url and not it.data.get("passthrough")))
    profile: dict[str, Any] = {}
    try:
        profile = (await call.tool("workspace.profile", summary=lambda r: {"saved": bool(r.get("profile"))})).get("profile") or {}
    except ToolNotAllowed:
        profile = {}
    site = call.site_url() or str(profile.get("website") or "")
    kit = profile.get("brand_kit") or {}
    answers = profile.get("answers") if isinstance(profile.get("answers"), dict) else {}
    inv = geopages.inventory(urls)
    configured = _list(call.setting("target_cities", []))
    answer_cities = _list(answers.get("cities"))
    profile_cities = _list(profile.get("cities"))
    local = bool(profile.get("local")) if profile.get("site_type") else bool(inv or profile_cities)
    if not (local or configured or answer_cities or inv):
        why = (f"Your business is not city-based ({profile.get('site_type_label') or 'no city pages found'}), so location pages are "
               "skipped. Add the cities you serve in this agent's settings if you do want city pages.")
        await call.log(why)
        call.notes.append(why)
        call.output("report", "# Location pages\n\n" + why)
        call.shared["locations"] = {"skipped": True}
        # One visible result instead of "0 items": the step ran and decided, and says why.
        return [FlowItem(title="Location pages: not needed for this site", text=why, url=site or None,
                         data={"kind": "location_skipped", "status": "skipped", "reason": why, "passthrough": False})]

    tgt = geopages.targets(configured=configured, profile_cities=profile_cities, answer_cities=answer_cities, existing=list(inv),
                           local=local, expand_big=bool(call.setting("expand_big_cities", True)),
                           home_state=home_state(kit, profile_cities), max_cities=int(call.setting("max_cities", 15)))
    pattern = str(call.setting("url_pattern", "") or "") or geopages.url_pattern(inv)
    await call.log(f"{sum(len(v) for v in inv.values())} city page(s) in the sitemap for {len(inv)} city(ies); {len(tgt)} target city(ies); "
                   f"pattern {pattern}")

    checks: list[dict[str, Any]] = []
    for city, city_urls in list(inv.items())[: int(call.setting("max_check_pages", 25))]:
        await call.check_cancel()
        url = city_urls[0]
        try:
            res = await call.tool("web.fetch", summary=lambda r: {"status": r.status}, url=url, robots=True)
        except (FetchError, RetryableError, ValueError) as exc:
            await call.log(f"{url} not read: {str(exc)[:120]}", "warn")
            continue
        if (res.status or 200) >= 400:
            checks.append({"url": url, "city": city, "score": 0, "words": 0, "title": None, "h1": "", "meta_description": None,
                           "schema_types": [], "lastmod": None, "findings": [{"check": "broken", "severity": "critical",
                                                                              "evidence": f"HTTP {res.status}", "fix": "Fix or redirect the page."}]})
            continue
        checks.append(geopages.check_page(res.text or "", url, city, kit))
    geopages.flag_duplicates(checks)

    brand = str(kit.get("name") or profile.get("brand") or "")
    service = str(call.setting("service_name", "") or "") or geopages.service_phrase(profile)
    plans = [geopages.plan_page(city, site=site, pattern=pattern, brand=brand, service=service, kit=kit, confirmed=conf, tier=tier, reason=why)
             for city, tier, why, conf in tgt if city not in inv]

    # Scaled-content gates: past 30 city pages every page must be clearly unique; past 50 new pages need a sign-off.
    live = len(checks)
    room = max(0, geopages.MAX_PAGES - live) if not call.setting("allow_over_50", False) else len(plans)
    for p in [p for p in plans if p["status"] == "ready"][room:]:
        p.update(status="opportunity", needs_data=True,
                 missing=[*p["missing"], f"more than {geopages.MAX_PAGES} city pages need your explicit sign-off (scaled content risk)"])
    if live + sum(1 for p in plans if p["status"] == "ready") >= geopages.WARN_PAGES:
        call.notes.append(f"{geopages.WARN_PAGES}+ city pages: each must be at least 60% unique, or search engines treat them as doorway pages")

    entries = [(c["url"], c.get("lastmod")) for c in checks if c["score"] > 0] + [(p["url"], None) for p in plans if p["status"] == "ready"]
    sitemap = geopages.sitemap_xml(entries) if entries else None
    prompt = geopages.fix_prompt(site, str(profile.get("platform") or ""), checks, plans, sitemap)

    rows = []
    for c in checks:
        rows.append(({"city": c["city"], "city_name": display_name(c["city"]), "tier": by_slug().get(c["city"]).tier if c["city"] in by_slug() else 2,
                      "status": "live" if c["score"] >= 70 else "needs_fixes", "page_url": c["url"], "score": c["score"],
                      "issues": [f["check"] for f in c["findings"]], "title": c.get("title"), "lastmod": c.get("lastmod"),
                      "next_step": c["findings"][0]["fix"] if c["findings"] else "Keep it up to date"}, c["city"]))
    for p in plans:
        rows.append(({"city": p["city"], "city_name": p["city_name"], "tier": p["tier"], "status": "planned" if p["status"] == "ready" else "opportunity",
                      "page_url": p["url"], "score": None, "issues": [], "title": p["title"], "lastmod": None,
                      "next_step": "Build the page" if p["status"] == "ready" else "; ".join(p["missing"])}, p["city"]))
    ds = call.setting("locations_dataset", "")
    if ds and rows:
        res = await call.tool("dataset.upsert", summary=lambda r: dict(r), dataset_id=ds, records=rows)
        await call.log(f"Locations dataset: {res.get('created', 0)} new, {res.get('updated', 0)} updated city row(s)")

    call.shared["locations"] = {"live": len(checks), "ready": sum(1 for p in plans if p["status"] == "ready"),
                                "opportunities": sum(1 for p in plans if p["status"] != "ready"), "pattern": pattern}
    body = report(site, pattern, checks, plans)
    if sitemap:
        body += "\n\n## sitemap-locations.xml\n\n```xml\n" + sitemap.strip() + "\n```"
    body += "\n\n## Prompt for your coding agent\n\n```text\n" + prompt + "\n```"
    call.output("report", body)

    out: list[FlowItem] = []
    for c in checks:
        out.append(FlowItem(title=f"{display_name(c['city'])}: {c['score']}/100", url=c["url"], data={
            "city": c["city"], "status": "live" if c["score"] >= 70 else "needs_fixes", "url": c["url"], "score": c["score"],
            "findings": c["findings"], "title": c.get("title"), "lastmod": c.get("lastmod"), "kind": "location_check"}))
    for p in plans:
        out.append(FlowItem(title=f"{p['city_name']}: {'new page' if p['status'] == 'ready' else 'opportunity'}", url=p["url"], data={
            "city": p["city"], "status": "planned" if p["status"] == "ready" else "opportunity", "url": p["url"], "score": None,
            "findings": [], "plan": p, "kind": "location_plan"}))
    if not out:
        msg = ("No city pages found and no target cities yet. Add the cities you serve in this agent's settings (or in the onboarding "
               "wizard) and run again.")
        call.notes.append(msg)
        out.append(FlowItem(title="Location pages: add your cities", text=msg, url=site or None,
                            data={"kind": "location_skipped", "status": "skipped", "reason": msg}))
    if out:
        out[0].data["fix_prompt"] = prompt
        out[0].data["sitemap_xml"] = sitemap
    return out
