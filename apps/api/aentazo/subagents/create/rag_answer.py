"""rag_answer: answers a lead's question from the workspace memory only. For each lead item whose message/text asks a
question, calls brain.search and lets the fast model answer using ONLY the returned snippets. The answer is accepted only
if it cites at least one returned snippet id and adds no number or link that is absent from the snippets; otherwise
item.data.rag_answer = {answer: None, reason: "no grounded answer"}. Success: {answer, sources}. Setting: rag_max_chunks (5)."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from aentazo.harness.budgets import BudgetExceeded
from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import JobError
from aentazo.services.text import normalize_space, numbers_in

NO_ANSWER = {"answer": None, "reason": "no grounded answer"}
QUESTION_START = re.compile(r"^(what|how|when|where|why|who|which|do|does|can|could|is|are|will|would|should)\b", re.I)
URL_RE = re.compile(r"https?://[^\s)>\]\"']+", re.I)


class RagOut(BaseModel):
    answer: str = Field(default="", max_length=700)
    sources: list[str] = Field(default_factory=list, max_length=10)


def question_of(item: FlowItem) -> str:
    """The question text of a lead item, or "" when it does not ask one. Deterministic."""
    text = normalize_space(str(item.data.get("message") or item.data.get("question") or item.text or ""))
    if not text:
        return ""
    for part in re.split(r"(?<=[.!?])\s+", text):
        if part.endswith("?") or QUESTION_START.match(part):
            return text[:400]
    return text[:400] if "?" in text else ""


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    limit = max(1, min(20, int(call.setting("rag_max_chunks", 5))))
    system = await call.system_prompt()
    answered = skipped = 0
    for it in items:
        q = question_of(it)
        if not q:
            continue
        await call.check_cancel()
        try:
            res = await call.tool("brain.search", summary=lambda r: {"results": len((r or {}).get("results") or [])}, query=q, limit=limit)
        except BudgetExceeded:
            raise
        except Exception as exc:  # a missing/failed memory search never blocks the lead
            await call.log(f"Memory search failed for {it.title[:60]}: {str(exc)[:160]}", "warn")
            it.data["rag_answer"] = dict(NO_ANSWER)
            skipped += 1
            continue
        snippets = [{"id": str(r["id"]), "text": normalize_space(str(r.get("text") or ""))[:600]}
                    for r in ((res or {}).get("results") or [])[:limit] if r.get("id") and r.get("text")]
        if not snippets:
            it.data["rag_answer"] = dict(NO_ANSWER)
            skipped += 1
            continue
        ids = {s["id"] for s in snippets}
        corpus = " ".join(s["text"] for s in snippets)
        allowed_nums = numbers_in(corpus, significant_only=False)
        allowed_urls = {u.rstrip(".,;") for u in URL_RE.findall(corpus)}

        def check(out: RagOut, ids: set[str] = ids, nums: set[str] = allowed_nums, urls: set[str] = allowed_urls) -> list[str]:
            if not out.answer.strip():
                return []  # an empty answer is the honest "I don't know"
            problems = []
            if not out.sources or not set(out.sources) <= ids:
                problems.append("sources must list at least one snippet id from the numbered snippets, and only those")
            extra = numbers_in(out.answer, significant_only=False) - nums
            if extra:
                problems.append(f"numbers not in the snippets: {', '.join(sorted(extra))}")
            bad = {u.rstrip(".,;") for u in URL_RE.findall(out.answer)} - urls
            if bad:
                problems.append(f"links not in the snippets: {', '.join(sorted(bad))}")
            return problems

        prompt = ("Lead question: " + q + "\n\nSnippets:\n" + "\n".join(f"[{s['id']}] {s['text']}" for s in snippets)
                  + "\n\nAnswer using only these snippets and list the ids you used. If they do not answer it, leave the answer empty.")
        try:
            out = await call.model(task="leadgen_rag_answer", prompt=prompt, schema=RagOut, system=system, validate=check,
                                   context={"question": q, "snippets": snippets})
        except BudgetExceeded:
            raise
        except (JobError, ValueError) as exc:
            await call.log(f"No grounded answer for {it.title[:60]}: {str(exc)[:160]}", "warn")
            it.data["rag_answer"] = dict(NO_ANSWER)
            skipped += 1
            continue
        if out.answer.strip() and out.sources and not check(out):
            it.data["rag_answer"] = {"answer": out.answer.strip(), "sources": list(dict.fromkeys(out.sources))}
            answered += 1
        else:
            it.data["rag_answer"] = dict(NO_ANSWER)
            skipped += 1
    await call.log(f"Questions: {answered} answered from memory, {skipped} without a grounded answer")
    return items
