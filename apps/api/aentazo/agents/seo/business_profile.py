"""Business Understanding (business_profile), the SEO room's first step: sitemap_read → page_fetch → html_extract → @self.

Reads the client's website and works out what the business is (seo/profile.py rules: site type, subjects, which SEO
features fit; the model only writes the one-line summary, audience and offerings). The profile is saved with the
`workspace.profile` tool, and from then on every agent's prompt carries it (harness/context.py), so:
- a product / SaaS / shop site never fails on "no cities": city and course planning is skipped and blogs are planned
  from the business's own subjects;
- the writer knows what the business sells and to whom.

A saved profile younger than `refresh_days` is reused (no re-read) unless the website changed."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from aentazo.agents.platform import onboarding
from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.seo import profile as biz


def fresh(saved: dict[str, Any] | None, site: str, days: int) -> bool:
    if not saved or days <= 0 or (saved.get("website") or "").rstrip("/") != site.rstrip("/"):
        return False
    try:
        at = datetime.fromisoformat(str(saved.get("updated_at")))
    except ValueError:
        return False
    return (datetime.now(UTC) - at).days < days


def report(p: dict[str, Any]) -> str:
    lines = [f"# What we understood about {p.get('brand') or p.get('website')}", "",
             f"- **Type:** {p.get('site_type_label')}", f"- **What it does:** {p.get('summary') or '—'}"]
    if p.get("audience"):
        lines.append(f"- **For:** {p['audience']}")
    if p.get("offerings"):
        lines.append(f"- **Offers:** {', '.join(p['offerings'])}")
    if p.get("topics"):
        lines.append(f"- **Subjects we will write about:** {', '.join(p['topics'][:10])}")
    lines += ["", "## Features for your site", "", *biz.feature_lines(p)]
    return "\n".join(lines)


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    site = str(call.shared.get("site_url") or call.site_url() or "").rstrip("/")
    saved = (await call.tool("workspace.profile", summary=lambda r: {"saved": bool(r.get("profile"))})).get("profile")
    if site and fresh(saved, site, int(call.setting("refresh_days", 7))):
        await call.log(f"Using the saved business profile ({saved.get('site_type_label')}); it is less than "
                       f"{call.setting('refresh_days', 7)} day(s) old")
        call.output("report", report(saved))
        return [FlowItem(title=f"Business profile for {saved.get('brand') or site}", url=site or None, data={"profile": saved})]

    out = await onboarding.run(call, items)
    proposal = out[0].data["proposal"] if out else {}
    prof = dict(proposal.get("profile") or {})
    if not prof:
        raise ValueError("The website could not be read, so the business is not understood yet")
    prof.setdefault("website", site or proposal.get("website") or "")
    if not prof.get("summary"):
        prof["summary"] = prof.get("description") or f"{prof.get('site_type_label')} at {prof['website']}"
    res = await call.tool("workspace.profile", summary=lambda r: {"saved": r.get("saved")}, profile=prof)
    prof = res.get("profile") or prof
    skipped = [k.replace("_", " ") for k, f in (prof.get("features") or {}).items() if not f.get("on")]
    await call.log(f"{prof.get('site_type_label')}: {len(prof.get('topics') or [])} subject(s)"
                   + (f"; skipped for this site: {', '.join(skipped)}" if skipped else ""))
    call.output("report", report(prof))
    return [FlowItem(title=f"Business profile for {prof.get('brand') or prof['website']}", url=prof["website"] or None,
                     data={"profile": prof})]
