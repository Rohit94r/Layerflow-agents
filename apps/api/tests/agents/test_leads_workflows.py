"""Lead Generation Room workflows and activation: every step's agent exists, nothing external is ever un-gated (even in the
no-pipeline-approval Autopilot), and activation creates empty, linked datasets without touching the SEO Room."""

from __future__ import annotations

from aentazo.harness.bridge import config_schema
from aentazo.harness.manifest import GATED_EFFECTS
from aentazo.harness.registry import SELF, get_registry
from tests.harness_helpers import API, activate


def _leads():
    reg = get_registry()
    team = next((t for t in reg.ordered_teams() if t.key == "leads"), None)
    assert team is not None, reg.problems
    return reg, team


def _wf(team, key):
    return next(w for w in team.workflows if w.key == key)


def _steps(w):
    return [{"agent": s} if isinstance(s, str) else s for s in w.steps]


def test_every_workflow_step_uses_a_registered_primary_agent():
    reg, team = _leads()
    assert team.workflows
    for w in team.workflows:
        assert w.steps, w.key
        for s in _steps(w):
            m = reg.get(s["agent"])
            assert m is not None and m.is_primary, f"{w.key}: {s['agent']}"


def test_autopilot_never_switches_an_approval_off():
    reg, team = _leads()
    w = _wf(team, "lead_full_autopilot")
    assert w.require_approval is False
    gated_subs = {m.key for m in reg.subagents() if m.effect in GATED_EFFECTS}
    for s in _steps(w):
        ov = s.get("overrides") or {}
        assert not [k for k, v in ov.items() if k.startswith("approve_") and v is False], f"{s['agent']} switches an approval off"
        assert "approval" not in ov, f"{s['agent']} overrides approval"
        m = reg.get(s["agent"])
        for effect in reg.effects_for(m.key):
            if effect not in GATED_EFFECTS:
                continue
            fields = {f["key"]: f for f in config_schema(m, reg)}
            field = fields.get(f"approve_{effect}")
            assert field is not None and field["default"] is True, f"{m.key}: approve_{effect} must default to on"
    assert gated_subs, "the room has gated sub-agents"


def test_every_leads_primary_with_effects_defaults_approvals_on():
    reg, team = _leads()
    seen = set()
    for key in team.agents:
        m = reg.get(key)
        for effect in reg.effects_for(key):
            if effect in GATED_EFFECTS:
                seen.add(effect)
                field = {f["key"]: f for f in config_schema(m, reg)}[f"approve_{effect}"]
                assert field["default"] is True, f"{key}: approve_{effect}"
    assert {"crm_push", "notify", "outreach"} <= seen


def test_leads_room_has_one_autopilot_plus_the_lead_desk_webhook():
    _, team = _leads()
    assert [w.key for w in team.workflows] == ["lead_full_autopilot", "lead_desk"]
    auto = _wf(team, "lead_full_autopilot")
    assert auto.autopilot and auto.trigger == "schedule" and auto.every_minutes <= 720
    assert {s["agent"] for s in _steps(auto)} == set(team.agents), "every agent of the room is in the autopilot"
    assert _wf(team, "lead_desk").trigger == "webhook"


def test_lead_desk_ends_with_a_welcome_email_only_composer():
    _, team = _leads()
    last = _steps(_wf(team, "lead_desk"))[-1]
    assert last["agent"] == "outreach_composer" and (last.get("overrides") or {}).get("outreach_mode") == "welcome"
    assert _wf(team, "lead_desk").require_approval is True


async def test_activating_leads_creates_empty_linked_datasets_and_no_seo_rows(authed):
    reg, team = _leads()
    report = await activate(authed, "leads")
    created = {d["slug"]: d["id"] for d in report["datasets"]}
    assert set(created) == {d["slug"] for d in team.datasets}
    for slug, ds_id in created.items():
        recs = (await authed.get(f"{API}/datasets/{ds_id}/records?limit=5")).json()
        assert recs["items"] == [], f"{slug} must start empty"
    agents = (await authed.get(f"{API}/agents")).json()["items"]
    by_kind = {a["kind"]: a for a in agents}
    for agent_key, settings in team.defaults.items():
        for setting, value in settings.items():
            if isinstance(value, str) and value.startswith("@"):
                assert by_kind[agent_key]["config"][setting] == created[value[1:]], f"{agent_key}.{setting}"
    seo = next(t for t in reg.ordered_teams() if t.key == "seo")
    assert not ({a["kind"] for a in agents} & set(seo.agents)), "activating leads must not create SEO agents"
    all_ds = (await authed.get(f"{API}/datasets")).json()["items"]
    assert not [d for d in all_ds if d["slug"].startswith("seo-")], "activating leads must not create SEO datasets"
    pipes = {p["key"] for p in report["pipelines"]}
    assert pipes == {w.key for w in team.workflows}
