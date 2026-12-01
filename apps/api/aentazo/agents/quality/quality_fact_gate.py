"""Quality & Fact Gate (@self): the deterministic pre-publish checklist (aentazo/seo/checklist.py), then an optional
model rubric that can only add concerns.

Same input → same verdict: by default the verdict depends on the rules alone and the rubric is advisory (its
score and issues are recorded). With `rubric_blocks` on, a rubric score below 3/5 also fails the item. A failed
item is flagged `quality_failed` and kept (the publisher skips it). A human override (`override_reason`) can waive
soft checks (length, images, SEO block) and is recorded with the reason; it never waives invented numbers,
template residue or duplicates."""

from __future__ import annotations

from pydantic import BaseModel, Field

from aentazo.harness.context import AgentCall
from aentazo.seo.checklist import HARD_CHECKS, plain, run_checklist, score
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import RetryableError
from aentazo.services.sanitize import wrap_source


class Rubric(BaseModel):
    score: int = Field(ge=1, le=5)
    issues: list[str] = Field(default_factory=list, max_length=6)


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    min_words = int(call.setting("min_words", 800))
    max_words = int(call.setting("max_words", 1600))
    banned = [str(p) for p in call.setting("banned_phrases", [])]
    require_images = bool(call.setting("require_images", True))
    check_seo = bool(call.setting("check_seo_block", True))
    use_rubric = bool(call.setting("use_rubric", True))
    rubric_blocks = bool(call.setting("rubric_blocks", False))
    override = str(call.setting("override_reason", "") or "").strip()
    passed = failed = 0

    async def gate(item: FlowItem) -> FlowItem:
        nonlocal passed, failed
        checks = run_checklist(item, min_words=min_words, max_words=max_words, banned=banned, require_images=require_images,
                               check_seo_block=check_seo)
        rubric = None
        body = item.formats.get("article") or item.main_body()
        if use_rubric and body.strip():
            failing = [c["key"] for c in checks if not c["ok"]]
            try:
                r = await call.model(task="quality_rubric", schema=Rubric, temperature=0.0, max_tokens=400, context={"flags": failing, "text": body},
                                     prompt="Score the DRAFT 1-5 for accuracy against the EVIDENCE, clarity and usefulness. List concrete issues.\n\n"
                                            + wrap_source(1, item.url or "", "evidence", "\n".join(
                                                str(e.get("text") or "") for e in item.data.get("evidence") or [] if isinstance(e, dict))
                                                or item.text or "", cap=5000)
                                            + "\n\nDRAFT\n" + plain(body)[:6000])
                rubric = {"score": r.score, "issues": r.issues, "blocking": rubric_blocks}
                if rubric_blocks:
                    checks.append({"key": "rubric", "ok": r.score >= 3, "detail": f"Rubric {r.score}/5" + (": " + "; ".join(r.issues[:3]) if r.issues else "")})
            except RetryableError as exc:
                rubric = {"score": None, "issues": [], "error": str(exc)[:160], "blocking": rubric_blocks}
        failing = [c for c in checks if not c["ok"]]
        verdict = "pass" if not failing else "fail"
        override_rec = None
        if failing and override:
            hard = [c["key"] for c in failing if c["key"] in HARD_CHECKS]
            if not hard:
                verdict = "overridden"
                override_rec = {"reason": override, "waived": [c["key"] for c in failing]}
                call.flag(item, "quality_override")
            else:
                override_rec = {"reason": override, "refused": hard, "note": "Invented numbers, template residue and duplicates cannot be waived"}
        ok = verdict in ("pass", "overridden")
        item.data["quality"] = {"passed": ok, "verdict": verdict, "score": score(checks), "checks": checks, "rubric": rubric,
                                "override": override_rec, "failed": [c["key"] for c in failing]}
        if ok:
            passed += 1
            if "quality_failed" in item.flags:
                item.flags.remove("quality_failed")
        else:
            failed += 1
            call.flag(item, "quality_failed")
            await call.log(f"'{item.title[:60]}' failed: " + "; ".join(c["detail"] for c in failing[:4]), "warn")
        await call.tool("content.save", item=item, summary=lambda cid: {"content_id": cid})
        return item

    out = await call.for_each(items, gate, label="Quality gate")
    await call.log(f"Quality gate: {passed} passed, {failed} failed")
    return out
