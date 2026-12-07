"""keyword_expand: seed templates × cities × courses × modifiers → unique keywords (deterministic), optionally widened
with free search suggestions. Templates use {city}, {course} and {modifier}; a placeholder a template does not
use is not multiplied. Without templates, the input items' titles are the seeds."""

from __future__ import annotations

import re

from aentazo.harness.context import AgentCall
from aentazo.seo.cities import normalise_city
from aentazo.seo.locale import course_key, expand, norm_keyword
from aentazo.platform.flow import FlowItem


def _list(value) -> list[str]:
    if isinstance(value, str):
        value = value.splitlines()
    return [str(v).strip() for v in value or [] if str(v).strip()]


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    templates = _list(call.setting("seed_templates", []))
    if not templates:
        templates = [it.title for it in items if it.title and it.title != "Input"]
    if not templates:
        raise ValueError("Add at least one seed template (e.g. 'best {course} colleges in {city}')")
    cities, courses, modifiers = (_list(call.setting(k, [])) for k in ("cities", "courses", "modifiers"))
    cap = int(call.setting("max_keywords", 500))
    rows, dropped = expand(templates, cities, courses, modifiers, cap)
    for t in templates:
        for ph in ("city", "course", "modifier"):
            if "{" + ph + "}" in t and not {"city": cities, "course": courses, "modifier": modifiers}[ph]:
                await call.log(f"Template '{t}' uses {{{ph}}} but no {ph} values are configured; skipped", "warn")
    if dropped:
        await call.log(f"Keyword cap {cap} reached: {dropped} more combination(s) were not added (raise max_keywords to include them)",
                       "warn")
    seen = {r["keyword"] for r in rows}

    if call.setting("use_autosuggest", False) and len(rows) < cap:
        lang, region = str(call.setting("language", "en")), str(call.setting("region", "IN"))
        budget = int(call.setting("max_suggest_requests", 10))
        added = 0
        for r in list(rows)[:budget]:
            await call.check_cancel()
            suggestions = await call.tool("suggest.keywords", summary=lambda s: {"suggestions": len(s)}, query=r["keyword"],
                                          language=lang, region=region)
            for s in suggestions or []:
                kw = norm_keyword(s)
                if not kw or kw in seen or len(rows) >= cap:
                    continue
                seen.add(kw)
                city = r["city"] if r["city"] and re.search(rf"\b{re.escape(r['city'].replace('-', ' '))}\b", kw) else None
                course = r["course"] if r["course"] and r["course"] in course_key(kw) else None
                rows.append({"keyword": kw, "city": normalise_city(city) if city else None, "course": course, "modifier": None,
                             "template": r["template"], "source": "suggest"})
                added += 1
        await call.log(f"Search suggestions added {added} keyword(s)")

    await call.log(f"{len(rows)} keyword(s) from {len(templates)} template(s) × {len(cities) or 1} city(ies) × {len(courses) or 1} "
                   f"course(s) × {len(modifiers) or 1} modifier(s)")
    call.shared["keyword_expand"] = {"keywords": len(rows), "templates": len(templates), "capped": dropped}
    return [FlowItem(title=r["keyword"], text=r["keyword"], data={
        "keyword": r["keyword"], "city": r["city"], "course": r["course"], "modifier": r["modifier"], "template": r["template"],
        "source": r.get("source") or "template"}) for r in rows]
