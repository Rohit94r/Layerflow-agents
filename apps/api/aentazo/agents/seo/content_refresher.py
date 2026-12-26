"""Content Refresher (@self): which published articles need a refresh is decided by rules; the writer model only writes the
refresh plan for the chosen ones.

Signals per published article (each cites the record it comes from):
  * age: published (or created) more than `min_age_days` ago;
  * quality: its saved quality score is below the workspace's auto-publish threshold;
  * SEO block: missing or rule-breaking title tag / meta description, no JSON-LD, no image;
  * thin: fewer than `min_words` words;
  * site audit: issues found on its live page (`audit_dataset`);
  * Search Console: opportunities for its live page (`gsc_dataset`).
Priority = the sum of the signal weights (capped at 100). The top `max_items` get a plan: sections to add or update, a title
tag and a meta description that pass services/seo_rules. A model answer that breaks a rule, or no model, gives the rules
plan instead (plan_source "rules"). Nothing is changed on the site; the report lists every plan."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from aentazo.harness.budgets import BudgetExceeded
from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.platform.quality import min_score_from_settings
from aentazo.queue.jobs import JobError
from aentazo.services.seo_rules import fit_meta, fit_title, validate_meta, validate_title_tag
from aentazo.services.text import words

WEIGHTS = {"age": 20, "quality": 25, "thin": 20, "no_image": 10, "no_title": 10, "bad_meta": 10, "no_jsonld": 10, "audit": 5, "gsc": 15}


class Section(BaseModel):
    heading: str = Field(min_length=2, max_length=120)
    action: Literal["add", "update"]
    why: str = Field(default="", max_length=240)


class RefreshPlan(BaseModel):
    summary: str = Field(min_length=10, max_length=600)
    sections: list[Section] = Field(min_length=1, max_length=6)
    title_tag: str = Field(min_length=10, max_length=80)
    meta_description: str = Field(min_length=40, max_length=200)


def _ev(record: str, field: str, value: Any) -> dict[str, Any]:
    return {"record": record, "field": field, "value": value if isinstance(value, int | float | bool) or value is None else str(value)[:300]}


def _age_days(rec: dict[str, Any], now: datetime) -> int | None:
    raw = rec.get("published_at") or rec.get("created_at")
    if not raw:
        return None
    try:
        when = datetime.fromisoformat(str(raw))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(0, (now - when).days)


def live_url(rec: dict[str, Any]) -> str | None:
    return next((p.get("url") for p in rec.get("publications") or [] if isinstance(p, dict) and p.get("status") == "published" and p.get("url")),
                None)


def _same_page(url: str | None, slug: str, page: str) -> bool:
    page = (page or "").rstrip("/")
    if not page:
        return False
    if url and url.rstrip("/") == page:
        return True
    return bool(slug) and page.endswith("/" + slug)


def headings(text: str) -> list[str]:
    return [ln.lstrip("#").strip() for ln in (text or "").splitlines() if ln.startswith("## ")][:12]


def assess(rec: dict[str, Any], *, now: datetime, min_age: int, min_words: int, threshold: int, audit: list[dict[str, Any]],
           gsc: list[dict[str, Any]]) -> tuple[int, list[str], list[dict[str, Any]], int | None]:
    """(priority, reasons, evidence, age) of one published article. No reason → priority 0."""
    record = f"content:{rec['id']}"
    seo = rec.get("seo") if isinstance(rec.get("seo"), dict) else {}
    quality = rec.get("quality") if isinstance(rec.get("quality"), dict) else {}
    url, slug = live_url(rec), str(rec.get("slug") or "")
    reasons: list[str] = []
    evidence: list[dict[str, Any]] = []
    score = 0
    age = _age_days(rec, now)
    if age is not None and age >= min_age:
        score += WEIGHTS["age"] + min(15, (age - min_age) // 60 * 5)
        reasons.append(f"Published {age} days ago (refresh after {min_age})")
        evidence.append(_ev(record, "published_at", rec.get("published_at") or rec.get("created_at")))
    q = quality.get("score")
    if isinstance(q, int | float) and not isinstance(q, bool) and q < threshold:
        score += WEIGHTS["quality"]
        reasons.append(f"Quality score {int(q)} is below your auto-publish threshold {threshold}")
        evidence.append(_ev(record, "quality.score", int(q)))
    n = len(words(rec.get("text") or ""))
    if 0 < n < min_words:
        score += WEIGHTS["thin"]
        reasons.append(f"Only {n} words (aim for at least {min_words})")
        evidence.append(_ev(record, "words", n))
    if not rec.get("images"):
        score += WEIGHTS["no_image"]
        reasons.append("No image")
        evidence.append(_ev(record, "images", 0))
    title_tag = str(seo.get("title_tag") or "")
    if not title_tag:
        score += WEIGHTS["no_title"]
        reasons.append("No SEO title tag")
        evidence.append(_ev(record, "seo.title_tag", None))
    meta = str(seo.get("meta_description") or "")
    meta_issues = validate_meta(meta) if meta else ["No meta description"]
    if meta_issues:
        score += WEIGHTS["bad_meta"]
        reasons.append(meta_issues[0])
        evidence.append(_ev(record, "seo.meta_description", meta or None))
    if not seo.get("json_ld"):
        score += WEIGHTS["no_jsonld"]
        reasons.append("No structured data (JSON-LD)")
        evidence.append(_ev(record, "seo.json_ld", None))
    for row in audit:
        if _same_page(url, slug, str(row.get("url") or "")) and row.get("issues"):
            issues = [str(i) for i in row.get("issues") or []]
            score += min(20, WEIGHTS["audit"] * len(issues))
            reasons.append(f"Site audit found on the live page: {', '.join(issues[:4])}")
            evidence.append(_ev(f"seo-audit:{row.get('url')}", "issues", ", ".join(issues)))
    for row in gsc:
        if _same_page(url, slug, str(row.get("page") or "")):
            score += WEIGHTS["gsc"]
            what = str(row.get("action") or row.get("opportunity") or "Search Console opportunity")
            reasons.append(f"Search Console: {what}" + (f" (query '{row.get('query')}')" if row.get("query") else ""))
            evidence.append(_ev(f"seo-gsc-opportunities:{row.get('key') or row.get('query')}", "opportunity", row.get("opportunity")))
    return (min(100, score) if reasons else 0), reasons, evidence, age


def rules_plan(rec: dict[str, Any], reasons: list[str]) -> dict[str, Any]:
    """The plan without a model: one section per kind of problem, a fitted title and meta from the article itself."""
    title = str(rec.get("title") or "")
    heads = headings(rec.get("text") or "")
    sections: list[dict[str, str]] = []
    if any("words" in r for r in reasons):
        sections.append({"heading": "Answer the reader's next question", "action": "add", "why": "The article is thin"})
    if any(r.startswith("Published") for r in reasons):
        sections.append({"heading": heads[0] if heads else "Introduction", "action": "update",
                         "why": "Check every fact and date against the current source; replace what changed"})
    if any("Search Console" in r for r in reasons):
        sections.append({"heading": "Cover the search queries people use", "action": "add", "why": "Search Console shows demand the page misses"})
    if not sections:
        sections.append({"heading": heads[-1] if heads else "Key takeaways", "action": "update", "why": "Fix the issues listed in the reasons"})
    summary = str(rec.get("summary") or title)
    return {"summary": f"Refresh '{title[:80]}': " + "; ".join(reasons[:3]) + ".", "sections": sections[:6],
            "title_tag": fit_title(title), "meta_description": fit_meta(summary)}


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    min_age = int(call.setting("min_age_days", 90))
    min_words = int(call.setting("min_words", 600))
    limit = max(1, int(call.setting("max_items", 5)))
    threshold = min_score_from_settings(getattr(call.tenant, "settings", None))
    published = await call.tool("content.list", summary=lambda r: {"items": len(r)}, status="published", limit=500, with_text=True)

    async def rows(key: str) -> list[dict[str, Any]]:
        ds = call.setting(key, "")
        return await call.tool("dataset.query", summary=lambda r: {"records": len(r)}, dataset_id=ds, limit=5000) if ds else []

    audit, gsc = await rows("audit_dataset"), await rows("gsc_dataset")
    now = datetime.now(UTC)
    ranked = []
    for rec in published:
        prio, reasons, evidence, age = assess(rec, now=now, min_age=min_age, min_words=min_words, threshold=threshold, audit=audit, gsc=gsc)
        if prio:
            ranked.append((prio, rec, reasons, evidence, age))
    ranked.sort(key=lambda r: (-r[0], str(r[1].get("published_at") or r[1].get("created_at") or "")))
    chosen = ranked[:limit]

    use_model = bool(call.setting("write_plans", True)) and call.manifest.uses_model
    system = await call.system_prompt() if use_model and chosen else ""
    out: list[FlowItem] = []
    model_plans = 0
    for prio, rec, reasons, evidence, age in chosen:
        await call.check_cancel()
        plan, source = rules_plan(rec, reasons), "rules"
        if use_model:
            heads = headings(rec.get("text") or "")

            def check(p: RefreshPlan, h1: str = str(rec.get("title") or "")) -> list[str]:
                return validate_title_tag(p.title_tag, h1=h1) + validate_meta(p.meta_description)

            try:
                p = await call.model(task="seo_refresh_plan", schema=RefreshPlan, system=system, validate=check,
                                     context={"title": rec.get("title"), "reasons": reasons, "headings": heads, "year": now.year},
                                     prompt=(f"ARTICLE: {rec.get('title')}\nWHY IT NEEDS A REFRESH:\n" + "\n".join(f"- {r}" for r in reasons)
                                             + "\nCURRENT HEADINGS:\n" + ("\n".join(f"- {h}" for h in heads) or "- (none)")
                                             + "\n\nARTICLE TEXT (excerpt)\n" + str(rec.get("text") or "")[:5000]
                                             + "\n\nWrite the refresh plan."))
                plan, source = p.model_dump(), "model"
                model_plans += 1
            except BudgetExceeded:
                raise
            except (JobError, ValueError) as exc:
                await call.log(f"'{str(rec.get('title'))[:60]}': rules plan used ({str(exc)[:120]})", "warn")
        url = live_url(rec)
        data = {"content_id": rec["id"], "title": rec.get("title") or rec.get("slug") or rec["id"], "url": url, "priority": prio,
                "age_days": age, "reasons": reasons, "evidence": evidence, "plan": plan, "plan_source": source}
        out.append(FlowItem(title=f"Refresh: {data['title']}", url=url, summary="; ".join(reasons[:3]), data=data))

    lines = [f"# {call.setting('report_title', '') or 'Content refresh plan'}", ""]
    if not out:
        lines.append("No published article needs a refresh right now" + (" (no published articles yet)." if not published else "."))
    else:
        lines.append(f"{len(out)} of {len(ranked)} article(s) that need a refresh, most urgent first "
                     f"({model_plans} plan(s) written by the model, {len(out) - model_plans} from the rules).")
        for it in out:
            d = it.data
            lines += ["", f"## {d['title']} (priority {d['priority']})", *[f"- {r}" for r in d["reasons"]], "",
                      f"New title: {d['plan']['title_tag']}", f"New meta description: {d['plan']['meta_description']}",
                      *[f"- {s['action'].capitalize()}: {s['heading']}" + (f" ({s['why']})" if s.get("why") else "") for s in d["plan"]["sections"]]]
    lines += ["", "Nothing was changed on your site. A refresh is a chance to do better, not a promise of a ranking change."]
    call.output("report", "\n".join(lines))
    await call.log(f"Content refresh: {len(ranked)} article(s) need work, {len(out)} plan(s) written")
    return out
