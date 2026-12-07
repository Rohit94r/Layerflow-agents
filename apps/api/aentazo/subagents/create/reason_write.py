"""reason_write: the fast model writes ONE sentence explaining a lead's score in plain words. The score, category,
breakdown and owner were already decided by rules (lead_scorer) and are never changed: the model output is validated
(the category must be echoed unchanged, no numbers other than the score and breakdown's) and, if it still fails or the
model is unavailable, a deterministic reason built from the breakdown is used. item.data.reason + reason_source."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from aentazo.harness.budgets import BudgetExceeded
from aentazo.harness.context import AgentCall
from aentazo.leads.scoring import rules_reason
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import JobError
from aentazo.services.text import numbers_in


class ReasonOut(BaseModel):
    reason: str = Field(min_length=10, max_length=300)
    category: Literal["hot", "warm", "cold"]


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    system = await call.system_prompt()
    model_used = fallback = 0
    upserts = []
    for it in items:
        d = it.data
        if d.get("score") is None or d.get("category") not in ("hot", "warm", "cold"):
            continue
        await call.check_cancel()
        breakdown = [str(b) for b in d.get("score_breakdown") or []]
        allowed = numbers_in(" ".join([str(d["score"]), *breakdown, str(d.get("course") or ""), str(d.get("city") or "")]),
                             significant_only=False)

        def check(out: ReasonOut, category: str = d["category"], allowed: set[str] = allowed) -> list[str]:
            problems = []
            if out.category != category:
                problems.append(f"category must stay '{category}' (it was decided by the scoring rules)")
            extra = numbers_in(out.reason, significant_only=False) - allowed
            if extra:
                problems.append(f"the reason may only use numbers from the score breakdown, not {', '.join(sorted(extra))}")
            return problems

        prompt = (f"Lead: {d.get('name') or d.get('company') or 'unknown'} · city {d.get('city') or 'unknown'} · course "
                  f"{d.get('course') or 'unknown'}\nScore: {d['score']}/100 → category {d['category']}\nRules that matched:\n"
                  + "\n".join(f"- {b}" for b in breakdown)
                  + "\n\nWrite one plain sentence for the sales team explaining why this lead got this category. Echo the category.")
        try:
            out = await call.model(task="ops_lead_reason", prompt=prompt, schema=ReasonOut, system=system, validate=check,
                                   context={"score": d["score"], "category": d["category"], "score_breakdown": breakdown})
            d["reason"], d["reason_source"] = out.reason.strip(), "model"
            model_used += 1
        except BudgetExceeded:
            raise
        except (JobError, ValueError) as exc:
            d["reason"], d["reason_source"] = rules_reason(d), "rules"
            fallback += 1
            await call.log(f"Rule-based reason used for {it.title[:60]}: {str(exc)[:160]}", "warn")
        if d.get("lead_id"):
            upserts.append(({"lead_id": d["lead_id"], "reason": d["reason"]}, d.get("source_url")))
    ds = str(call.setting("leads_dataset", "") or "")
    if ds and upserts:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ds, records=upserts)
    await call.log(f"Reasons written: {model_used} by the model, {fallback} from the rules")
    return items
