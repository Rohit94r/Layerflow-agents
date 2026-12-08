"""evidence_build: the evidence contract every later step writes against. For each item, collects factual sentences
(those with numbers first) from its sources and turns the client's local dataset records into evidence lines.
Writers may only use numbers that appear here; the claim verifier checks exactly that. Deterministic."""

from __future__ import annotations

from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.services.text import numbers_in, sentences, word_count

FIELD_LABELS = {
    "fees_total": "Total fees", "fees": "Fees", "avg_package": "Average package (LPA)", "highest_package": "Highest package (LPA)",
    "placement_rate": "Placement rate (%)", "nirf_rank": "NIRF rank", "courses": "Courses offered", "entrance_exams": "Entrance exams",
    "rating": "Rating", "type": "Type", "established": "Established", "seats": "Seats", "accreditation": "Accreditation",
}
SKIP_FIELDS = {"key", "name", "city", "state", "website", "source_url", "aliases", "notes", "sample", "evidence"}


def _fmt(value: Any) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    return str(value)


def record_lines(rec: dict[str, Any]) -> list[tuple[str, str | None]]:
    name = str(rec.get("name") or rec.get("key") or "Record")
    where = f" ({rec['city']})" if rec.get("city") else ""
    out = []
    for k, v in rec.items():
        if k in SKIP_FIELDS or v in (None, "", [], {}) or isinstance(v, dict):
            continue
        label = FIELD_LABELS.get(k, k.replace("_", " ").capitalize())
        out.append((f"{name}{where}: {label}: {_fmt(v)}", rec.get("source_url") or rec.get("website")))
    return out


def source_texts(it: FlowItem) -> list[dict[str, Any]]:
    srcs = [s for s in it.data.get("sources") or [] if isinstance(s, dict) and (s.get("text") or s.get("summary"))]
    if srcs:
        return [{"url": s.get("url"), "title": s.get("title"), "text": s.get("text") or s.get("summary") or ""} for s in srcs]
    if it.text or it.summary:
        return [{"url": it.url, "title": it.source_name or it.title, "text": it.text or it.summary or ""}]
    return []


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    cap = int(call.setting("max_evidence", 15))
    per_source = int(call.setting("max_evidence_per_source", 6))
    empty = 0
    for it in items:
        evidence: list[dict[str, Any]] = []
        seen: set[str] = set()

        def add(text: str, url: str | None, title: str | None, kind: str) -> None:
            t = " ".join(text.split())[:400]
            if not t or t.lower() in seen or len(evidence) >= cap:
                return
            seen.add(t.lower())
            evidence.append({"id": f"e{len(evidence) + 1}", "text": t, "source_url": url, "source_title": title, "kind": kind,
                             "numbers": sorted(numbers_in(t, significant_only=False))})

        records = [r for r in it.data.get("local_records") or [] if isinstance(r, dict)]
        if not records and isinstance(it.data.get("local_data"), dict) and it.data["local_data"]:
            records = [it.data["local_data"]]
        for rec in records:
            for line, url in record_lines(rec):
                add(line, url, f"Your data: {rec.get('name') or rec.get('key') or 'record'}", "dataset")
        for src in source_texts(it):
            sents = [s for s in sentences(src["text"]) if 6 <= word_count(s) <= 70]
            numeric = [s for s in sents if numbers_in(s)]
            plain = [s for s in sents if not numbers_in(s)]
            for s in (numeric + plain)[:per_source]:
                add(s, src["url"], src["title"], "source")
        it.data["evidence"] = evidence
        if not evidence:
            empty += 1
            call.flag(it, "no_evidence")
    await call.log(f"Evidence for {len(items)} item(s): {sum(len(i.data['evidence']) for i in items)} line(s)"
                   + (f"; {empty} item(s) without any evidence (flagged)" if empty else ""))
    return items
