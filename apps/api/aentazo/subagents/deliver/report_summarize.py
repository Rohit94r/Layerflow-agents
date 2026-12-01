"""report_summarize: a markdown report of what this step produced — counts, statuses, flags, published and verified
URLs, recommendations, leads — computed from the items and the team's shared facts (call.shared["report_facts"]).
An optional one-paragraph narrative by the fast model may only rephrase these facts: every number it writes must be
one of the computed numbers (validated + repaired; otherwise the narrative is left out). call.output("report")."""

from __future__ import annotations

from collections import Counter
from typing import Any

from pydantic import BaseModel, Field

from aentazo.harness.budgets import BudgetExceeded
from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import JobError
from aentazo.services.text import numbers_in


class SummaryOut(BaseModel):
    summary: str = Field(min_length=10, max_length=900)
    highlights: list[str] = Field(default_factory=list, max_length=8)


def build_facts(items: list[FlowItem], shared_facts: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    """(markdown lines, facts dict) — deterministic."""
    facts: dict[str, Any] = {"items": len(items), **{k: v for k, v in (shared_facts or {}).items() if isinstance(v, int | float | str)}}
    lines: list[str] = []
    flags = Counter(f for it in items for f in it.flags)
    published = [(it.title, (it.data.get("publication") or {}).get("live_url")) for it in items
                 if isinstance(it.data.get("publication"), dict) and (it.data.get("publication") or {}).get("live_url")]
    verified = [it for it in items if isinstance(it.data.get("verification"), dict)]
    passed = [it for it in verified if it.data["verification"].get("passed")]
    recs = [it for it in items if it.data.get("recommendation")]
    leads = [it for it in items if it.data.get("category") in ("hot", "warm", "cold")]
    cards = [it for it in items if isinstance(it.data.get("card"), dict)]
    facts.update(published=len(published), verified=len(verified), verified_passed=len(passed), recommendations=len(recs),
                 leads=len(leads), review_cards=len(cards))
    lines.append(f"- Items: **{len(items)}**")
    for key, value in sorted((shared_facts or {}).items()):
        if isinstance(value, int | float | str) and not isinstance(value, bool):
            lines.append(f"- {key.replace('_', ' ').capitalize()}: **{value}**")
    if published:
        lines += ["", "## Published", ""] + [f"- [{t[:90]}]({u})" for t, u in published[:30]]
    if verified:
        lines += ["", f"## Live verification: {len(passed)} of {len(verified)} passed", ""]
        for it in verified[:30]:
            v = it.data["verification"]
            lines.append(f"- {'✅' if v.get('passed') else '❌'} {v.get('url')} (HTTP {v.get('http_status')})"
                         + (f" — {'; '.join(v.get('mismatches') or [])[:200]}" if not v.get("passed") else ""))
    if recs:
        lines += ["", "## Recommendations", ""]
        for it in sorted(recs, key=lambda x: -(x.data.get("priority") or 0))[:20]:
            lines.append(f"- **{it.data.get('priority', '')}** {it.data['recommendation']}" + (f" — {it.data.get('why')}" if it.data.get("why") else ""))
    if leads:
        cats = Counter(it.data["category"] for it in leads)
        facts.update(hot=cats.get("hot", 0), warm=cats.get("warm", 0), cold=cats.get("cold", 0))
        lines += ["", f"## Leads: {cats.get('hot', 0)} hot · {cats.get('warm', 0)} warm · {cats.get('cold', 0)} cold", ""]
        for it in sorted(leads, key=lambda x: -(x.data.get("score") or 0))[:30]:
            d = it.data
            lines.append(f"- {d.get('score')} {d['category']}: {d.get('name') or d.get('company') or d.get('email')} "
                         f"({d.get('city') or 'no city'}) → {d.get('owner') or 'unassigned'}")
    if cards:
        lines += ["", f"## Waiting for you: {len(cards)}", ""] + [f"- {it.title[:120]}" for it in cards[:30]]
    if flags:
        lines += ["", "## Flags", ""] + [f"- `{f}` × {n}" for f, n in flags.most_common(15)]
    return lines, facts


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    title = str(call.setting("report_title", "") or f"{call.primary.name} report")
    lines, facts = build_facts(items, call.shared.get("report_facts") or {})
    narrative = None
    if items and call.setting("report_narrative", True):
        allowed = numbers_in(" ".join([*lines, *(it.title for it in items)]), significant_only=False)

        def grounded(out: SummaryOut) -> list[str]:
            extra = numbers_in(" ".join([out.summary, *out.highlights]), significant_only=False) - allowed
            return [f"use only the numbers in the facts (not {', '.join(sorted(extra))})"] if extra else []

        try:
            out = await call.model(task="report_summary", schema=SummaryOut, validate=grounded,
                                   prompt="Summarise these facts in one short paragraph for a non-technical client. Do not add facts "
                                          "or numbers.\n\n" + "\n".join(lines),
                                   context={"items": [{"title": it.title} for it in items[:20]], "facts": facts})
            narrative = out.summary.strip()
        except BudgetExceeded as exc:
            await call.log(f"Narrative skipped: {exc}", "warn")
        except (JobError, ValueError) as exc:
            await call.log(f"Narrative skipped (the report keeps the computed facts only): {str(exc)[:160]}", "warn")
    md = "\n".join([f"# {title}", "", *([narrative, ""] if narrative else []), *lines]).strip()
    call.output("report", md)
    call.shared["report"] = {"title": title, "facts": facts}
    return items
