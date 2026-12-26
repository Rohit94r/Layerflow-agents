"""Quality score breakdown and the auto-publish rule. Pure functions, no I/O, so the rule is unit-tested.

Auto-publish rule (cannot be talked around by a model or by autopilot):
  * a score at or above the threshold may be delivered;
  * a score below it is held for review;
  * no score at all is held for review (never published blindly).
The threshold is a workspace setting (`settings.automation.auto_publish_min_score`). The default is 75 and values below 70
are ignored (70 is the safety floor): a workspace may only be stricter.

Hard failures (invented numbers, template residue, duplicates) are never published automatically, whatever the score."""

from __future__ import annotations

from typing import Any

DEFAULT_MIN_SCORE = 75
MIN_FLOOR = 70
HARD_KEYS = frozenset({"numbers_traced", "no_placeholders", "not_duplicate", "ungrounded_numbers", "duplicate"})
MAX_MIN_SCORE = 100

# check key → (label, plain-language fix). The penalty of each check lives in quality_gate.PENALTY.
CHECKS: dict[str, tuple[str, str]] = {
    "ungrounded_numbers": ("Every number comes from the source", "Remove or source each number the article states that the source page does not contain."),
    "banned_phrases": ("No banned or salesy phrases", "Rewrite the sentences that use the banned phrases listed in the detail."),
    "too_short": ("Long enough to be useful", "Add sections that answer the reader's next question until the article reaches the minimum length."),
    "too_long": ("Not padded", "Cut repeated points and filler until the article is under the maximum length."),
    "duplicate": ("Not a copy of recent content", "Change the angle or merge it with the existing article instead of publishing a near-duplicate."),
    "low_rubric_score": ("Editor rubric (accuracy, clarity, voice)", "Fix the editor's issues listed in the detail, then run the quality gate again."),
}


def min_score_from_settings(settings: dict[str, Any] | None) -> int:
    """The workspace's auto-publish threshold: default 75, never lower than 70, never above 100."""
    raw = ((settings or {}).get("automation") or {}).get("auto_publish_min_score")
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_MIN_SCORE
    return max(MIN_FLOOR, min(MAX_MIN_SCORE, value))


def build_checks(flags: list[str], notes: dict[str, str], penalty: dict[str, int], *, ran: list[str]) -> list[dict[str, Any]]:
    """Every check that ran, passed or failed, with its penalty and the plain fix. Shape read by the dashboard and
    by `_article_change` (`key`, `ok`, `detail`)."""
    out = []
    for key in ran:
        label, fix = CHECKS.get(key, (key.replace("_", " "), "Review and fix this check."))
        failed = key in flags
        out.append({"key": key, "label": label, "ok": not failed, "penalty": penalty.get(key, 10) if failed else 0,
                    "detail": notes.get(key) or ("Passed" if not failed else "Failed"), "fix": fix if failed else None})
    return out


def publish_decision(score: int | None, threshold: int, *, failed_checks: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Decide whether auto-publish may deliver an item. `allowed` is False with an exact, plain reason otherwise."""
    threshold = max(MIN_FLOOR, int(threshold))
    failed = [c for c in failed_checks or [] if isinstance(c, dict) and not c.get("ok", True)]
    hard = [c for c in failed if c.get("key") in HARD_KEYS]
    if score is None:
        return {"allowed": False, "score": None, "threshold": threshold, "failed_checks": failed, "code": "no_score",
                "reason": f"No quality score exists for this item, so it was not published automatically (it needs {threshold}+). "
                          "Run the quality gate on it or approve it manually.",
                "fixes": ["Run the quality gate (Fix & rerun) to score this item, or review and approve it yourself."]}
    if score < threshold:
        names = ", ".join(str(c.get("label") or c.get("key")) for c in failed) or "see the quality breakdown"
        return {"allowed": False, "score": score, "threshold": threshold, "failed_checks": failed, "code": "below_threshold",
                "reason": f"Quality score {score} is below the auto-publish threshold {threshold}. Failed checks: {names}.",
                "fixes": [str(c["fix"]) for c in failed if c.get("fix")] or ["Improve the article, then run the quality gate again, or approve it manually."]}
    if hard:
        names = ", ".join(str(c.get("label") or c.get("key")) for c in hard)
        return {"allowed": False, "score": score, "threshold": threshold, "failed_checks": failed, "code": "hard_check_failed",
                "reason": f"Quality score {score} meets the threshold {threshold}, but a check that is never waived failed: {names}.",
                "fixes": [str(c["fix"]) for c in hard if c.get("fix")] or ["Fix the failed check, then run the quality gate again, or approve it manually."]}
    return {"allowed": True, "score": score, "threshold": threshold, "failed_checks": failed, "code": "ok",
            "reason": f"Quality score {score} meets the auto-publish threshold {threshold}.", "fixes": []}


def human_reviewed(quality: dict[str, Any] | None) -> bool:
    """True when a person approved or published this item themselves (the review the score rule stands in for)."""
    return isinstance(quality, dict) and bool(quality.get("reviewed_by"))


def mark_reviewed(quality: dict[str, Any] | None, user_id: Any, at: str) -> dict[str, Any]:
    """A copy of the quality record that says who reviewed the item and when; a held item stops being held."""
    out = {k: v for k, v in (quality if isinstance(quality, dict) else {}).items() if k != "publish_hold"}
    out["reviewed_by"], out["reviewed_at"] = str(user_id), at
    return out


def hold_record(decision: dict[str, Any], at: str) -> dict[str, Any]:
    """What is stored on the content item (quality.publish_hold) and shown in the dashboard when an item is held."""
    return {"code": decision["code"], "reason": decision["reason"], "score": decision["score"], "threshold": decision["threshold"],
            "fixes": decision["fixes"], "failed_checks": [c.get("key") for c in decision["failed_checks"]], "at": at}
