"""The auto-publish rule and the quality breakdown, as pure rules: 70+ goes out, below 70 or no score is held with an exact
reason, the threshold is configurable but never below 70."""

from __future__ import annotations

import pytest

from aentazo.platform.kinds.quality_gate import PENALTY
from aentazo.platform.quality import (DEFAULT_MIN_SCORE, build_checks, hold_record, human_reviewed, mark_reviewed, min_score_from_settings,
                                      publish_decision)


@pytest.mark.parametrize("score,allowed", [(100, True), (70, True), (69, False), (0, False), (None, False)])
def test_threshold_70_boundary(score, allowed):
    d = publish_decision(score, 70)
    assert d["allowed"] is allowed
    if not allowed:
        assert str(70) in d["reason"] and d["fixes"], "a hold always says the threshold and what to fix"


def test_missing_score_is_held_with_its_own_reason():
    d = publish_decision(None, 70)
    assert d["code"] == "no_score" and "No quality score" in d["reason"]


def test_below_threshold_names_the_score_and_failed_checks():
    checks = build_checks(["banned_phrases", "too_short"], {"banned_phrases": "banned: best ever"}, PENALTY, ran=["too_short", "banned_phrases", "duplicate"])
    d = publish_decision(50, 70, failed_checks=checks)
    assert d["code"] == "below_threshold" and "50" in d["reason"] and "70" in d["reason"]
    assert "No banned or salesy phrases" in d["reason"] and "Long enough to be useful" in d["reason"]
    assert any("banned phrases" in f for f in d["fixes"])


def test_build_checks_lists_passed_and_failed_with_penalties():
    checks = build_checks(["duplicate"], {"duplicate": "duplicates recent content"}, PENALTY, ran=["too_short", "duplicate"])
    by = {c["key"]: c for c in checks}
    assert by["too_short"]["ok"] and by["too_short"]["penalty"] == 0 and by["too_short"]["fix"] is None
    assert not by["duplicate"]["ok"] and by["duplicate"]["penalty"] == PENALTY["duplicate"] and by["duplicate"]["fix"]


@pytest.mark.parametrize("raw,expected", [(None, 75), ("x", 75), (40, 70), (69, 70), (70, 70), (85, 85), (150, 100)])
def test_threshold_setting_defaults_to_75_and_never_goes_below_70(raw, expected):
    settings = {} if raw is None else {"automation": {"auto_publish_min_score": raw}}
    assert min_score_from_settings(settings) == expected
    assert min_score_from_settings(None) == DEFAULT_MIN_SCORE


def test_a_stricter_threshold_holds_a_score_that_passes_70():
    assert publish_decision(80, min_score_from_settings({"automation": {"auto_publish_min_score": 90}}))["allowed"] is False


def test_human_review_is_recorded_and_clears_a_hold():
    q = {"score": 40, "publish_hold": hold_record(publish_decision(40, 70), "2026-01-01T00:00:00+00:00")}
    assert not human_reviewed(q)
    reviewed = mark_reviewed(q, "user-1", "2026-01-02T00:00:00+00:00")
    assert human_reviewed(reviewed) and "publish_hold" not in reviewed and reviewed["score"] == 40


def test_a_hard_failure_is_never_auto_published_whatever_the_score():
    checks = [{"key": "not_duplicate", "label": "Not a duplicate", "ok": False, "fix": "Change the angle."}]
    d = publish_decision(90, 75, failed_checks=checks)
    assert d["allowed"] is False and d["code"] == "hard_check_failed" and "Not a duplicate" in d["reason"]
    assert publish_decision(75, 75)["allowed"] is True and publish_decision(74, 75)["allowed"] is False
