"""Teams (rooms) API: registry, activation (idempotent, versioned agents, datasets, workflows), room summaries driven
by real rows only, live state, agent detail, keyword map + leads (empty until agents produce rows), onboarding apply."""

from __future__ import annotations

from tests.harness_helpers import activate

API = "/api/v1"
ROOMS_WITH_SETTINGS = ("seo", "leads", "content", "quality", "platform", "scraper", "images")


async def test_registry_and_teams_before_activation(authed):
    reg = (await authed.get(f"{API}/registry")).json()
    assert reg["problems"] == []
    assert reg["teams"][0]["key"] == "seo"
    assert {m["key"] for m in reg["primaries"]} >= {"keyword_locale", "lead_scorer", "quality_fact_gate"}
    teams = (await authed.get(f"{API}/teams")).json()["items"]
    assert [t["key"] for t in teams][:2] == ["seo", "leads"]
    seo = teams[0]
    assert seo["activated"] is False and all(a["status"] == "not_installed" and a["agent_id"] is None for a in seo["agents"])
    assert seo["live"] == {"running": 0, "awaiting_approval": 0, "runs_7d": 0, "last_run": None}, "no invented activity"
    assert (await authed.get(f"{API}/teams/nope")).status_code == 404
    # Harness agents are platform kinds but not listed as engines.
    kinds = {t["kind"] for t in (await authed.get(f"{API}/agent-types")).json()["items"]}
    assert "keyword_locale" not in kinds


async def test_activate_seo_room_is_idempotent_and_creates_real_empty_datasets(authed):
    report = await activate(authed, "seo")
    keys = {a["key"] for a in report["agents"]}
    assert {"site_crawler", "keyword_locale", "blog_writer", "publisher_verifier", "quality_fact_gate"} <= keys
    assert all(a["created"] for a in report["agents"])
    assert {p["key"] for p in report["pipelines"]} == {"seo_autopilot", "seo_content_team", "seo_site_team"}
    assert {d["slug"] for d in report["datasets"]} >= {"seo-keyword-map", "seo-page-plan", "seo-audit", "seo-live-checks"}
    again = await activate(authed, "seo")
    assert not any(a["created"] for a in again["agents"]) and not any(p["created"] for p in again["pipelines"])

    kw = next(a for a in report["agents"] if a["key"] == "keyword_locale")
    agent = (await authed.get(f"{API}/agents/{kw['id']}")).json()
    assert agent["kind"] == "keyword_locale" and agent["version"] == 1
    ds_ids = {d["slug"]: d["id"] for d in report["datasets"]}
    assert agent["config"]["keyword_map_dataset"] == ds_ids["seo-keyword-map"], "@slug defaults resolve to the workspace dataset"
    versions = (await authed.get(f"{API}/agents/{kw['id']}/versions")).json()["items"]
    assert versions and versions[0]["version"] == 1

    team = (await authed.get(f"{API}/teams/seo")).json()
    assert team["activated"] is True
    assert all(d["records"] == 0 for d in team["datasets"]), "datasets start empty: nothing is invented"
    assert "keyword_expand" in team["manifests"] and team["compositions"]["keyword_locale"][-1]["use"] == "@self"
    site_team = next(w for w in team["workflows"] if w["key"] == "seo_site_team")
    assert site_team["enabled"] is False, "schedules start paused until the client switches them on"

    live = (await authed.get(f"{API}/teams/seo/live")).json()
    assert live["run"] is None and live["events"] == []
    km = (await authed.get(f"{API}/keyword-map")).json()
    assert km["items"] == [] and km["page_plan"] == [] and km["dataset_id"] == ds_ids["seo-keyword-map"]


async def test_agent_detail_exposes_harness_and_customisation(authed):
    report = await activate(authed, "seo")
    detail = (await authed.get(f"{API}/registry/agents/blog_writer")).json()
    assert detail["manifest"]["kind"] == "primary" and detail["agent"]["id"] == next(a["id"] for a in report["agents"] if a["key"] == "blog_writer")
    assert [s["use"] for s in detail["composition"]][-1] == "@self"
    keys = {f["key"] for f in detail["config_schema"]}
    assert {"tools_blocked", "max_model_calls"} <= keys
    assert "agents/blog_writer" in detail["prompt_keys"]
    # Customising = a validated, versioned config change; restore brings the old version back.
    agent_id = detail["agent"]["id"]
    off = [s["use"] for s in detail["composition"] if s["use"] != "@self" and not s["locked"]][:1]
    r = await authed.patch(f"{API}/agents/{agent_id}", json={"config": {**detail["agent"]["config"], "substeps_off": off},
                                                              "version_note": "switch a step off"})
    assert r.status_code == 200, r.text
    assert r.json()["version"] == 2 and r.json()["config"]["substeps_off"] == off
    bad = await authed.patch(f"{API}/agents/{agent_id}", json={"config": {**detail["agent"]["config"], "not_a_setting": 1}})
    assert bad.status_code == 422
    restored = await authed.post(f"{API}/agents/{agent_id}/versions/1/restore")
    assert restored.status_code == 200, restored.text
    assert (await authed.get(f"{API}/agents/{agent_id}")).json()["config"].get("substeps_off") != off


async def test_lead_room_and_onboarding_apply(authed):
    report = await activate(authed, "leads")
    from aentazo.harness.registry import get_registry

    team = get_registry().teams["leads"]  # the room's agents and workflows come from config/teams/leads.yaml, never a hardcoded list
    assert {a["key"] for a in report["agents"]} == set(team.agents) and {"lead_finder", "lead_scorer"} <= set(team.agents)
    assert {p["key"] for p in report["pipelines"]} == {w.key for w in team.workflows} and {"lead_desk", "lead_finder_run"} <= {w.key for w in team.workflows}
    leads = (await authed.get(f"{API}/leads")).json()
    assert leads["items"] == [] and leads["stats"] == {"total": 0, "hot": 0, "warm": 0, "cold": 0}

    r = await authed.post(f"{API}/onboarding/apply", json={"website": "collegeapplier.example.com", "cities": ["pune", "mumbai"],
                                                           "courses": ["btech"], "seed_templates": ["best {course} colleges in {city}"],
                                                           "feeds": [], "teams": ["seo", "leads"]})
    assert r.status_code == 200, r.text
    kw = next(a for rep in r.json()["reports"] for a in rep["agents"] if a["key"] == "keyword_locale")
    cfg = (await authed.get(f"{API}/agents/{kw['id']}")).json()["config"]
    assert cfg["cities"] == ["pune", "mumbai"] and cfg["courses"] == ["btech"]
    scorer = next(a for a in report["agents"] if a["key"] == "lead_scorer")
    updated = (await authed.get(f"{API}/agents/{scorer['id']}")).json()
    assert updated["version"] == 2, "an existing agent gets the onboarding settings as a new, reversible version"
    assert (await authed.post(f"{API}/onboarding/apply", json={"website": "x", "teams": ["seo"]})).status_code == 422


async def test_auto_setup_reads_the_connected_website(authed, monkeypatch):
    """No onboarding form: the room is set up from the website of a connection, and nothing is invented."""
    from aentazo.api import teams as teams_api

    r = await authed.post(f"{API}/teams/seo/auto-setup", json={})
    assert r.json()["status"] == "no_website"

    conn = await authed.post(f"{API}/connections", json={"name": "Blog", "kind": "nextjs", "config": {
        "endpoint_url": "https://blog.example.com/api/aentazo", "signing_secret": "s3cret-value-123"}})
    assert conn.status_code in (200, 201), conn.text

    seen: list[str] = []

    async def fake(db, tenant, url):
        seen.append(url)
        return {"ok": True, "error": None, "logs": [], "proposal": {
            "pages_read": 4, "cities": ["pune", "mumbai"], "courses": ["btech"],
            "seed_templates": ["best {course} colleges in {city}"], "feeds": []}}

    monkeypatch.setattr(teams_api, "_discover", fake)
    out = (await authed.post(f"{API}/teams/seo/auto-setup", json={})).json()
    assert out["status"] == "configured", out
    assert seen == ["https://blog.example.com"], "the site is the origin of the connection's receiver URL"
    kw = next(a for a in (await authed.get(f"{API}/teams/seo")).json()["agents"] if a["key"] == "keyword_locale")
    cfg = (await authed.get(f"{API}/agents/{kw['agent_id']}")).json()["config"]
    assert cfg["cities"] == ["pune", "mumbai"] and cfg["courses"] == ["btech"] and cfg["seed_templates"]
    assert cfg["local_dataset"], "the local-facts table is linked so the site's own facts unlock city pages"
    again = (await authed.post(f"{API}/teams/seo/auto-setup", json={})).json()
    assert again["status"] == "ready" and len(seen) == 1, "a configured room is not re-read"


async def test_auto_setup_reports_what_the_site_does_not_state(authed, monkeypatch):
    from aentazo.api import teams as teams_api

    await authed.post(f"{API}/connections", json={"name": "Blog", "kind": "nextjs", "config": {
        "endpoint_url": "https://blog.example.com/api/aentazo", "signing_secret": "s3cret-value-123"}})

    async def thin(db, tenant, url):
        return {"ok": True, "error": None, "logs": [], "proposal": {"pages_read": 1, "cities": [], "courses": [], "seed_templates": [], "feeds": []}}

    monkeypatch.setattr(teams_api, "_discover", thin)
    out = (await authed.post(f"{API}/teams/seo/auto-setup", json={})).json()
    assert out["status"] == "partial" and "keyword_locale.cities" in out["missing"]


async def test_results_and_excel_export(authed):
    from io import BytesIO

    from openpyxl import load_workbook

    await activate(authed, "seo")
    res = (await authed.get(f"{API}/teams/seo/results")).json()
    assert {t["slug"] for t in res["tables"]} >= {"seo-keyword-map", "seo-page-plan", "seo-audit", "seo-live-checks"}
    assert res["articles"] == [] and res["counts"]["articles"] == 0, "nothing is invented before a run"
    r = await authed.get(f"{API}/teams/seo/export.xlsx")
    assert r.status_code == 200 and "spreadsheetml" in r.headers["content-type"]
    wb = load_workbook(BytesIO(r.content))
    assert {"Summary", "Articles", "Agent reports"} <= set(wb.sheetnames)
    assert (await authed.get(f"{API}/teams/nope/results")).status_code == 404


async def test_seo_room_agents_get_their_playbooks_once(authed):
    """Activating the room gives each agent its built-in SEO playbooks (brain skills); a second activation adds nothing,
    and a skill the owner archived is not brought back."""
    first = await activate(authed, "seo")
    assert {"headline-craft", "evidence-first-writing", "on-page-basics"} <= set(first["skills"])
    skills = (await authed.get(f"{API}/brain/skills")).json()
    items = skills["items"] if isinstance(skills, dict) else skills
    by_name = {s["name"]: s for s in items}
    assert by_name["headline-craft"]["agents"] == ["blog_writer"] and by_name["headline-craft"]["status"] == "active"
    assert (await activate(authed, "seo"))["skills"] == []


async def test_builtin_playbooks_update_unless_the_owner_edited_them(authed):
    from sqlalchemy import select

    from aentazo.brain.models import BrainSkill
    from aentazo.core.db import session_factory

    await activate(authed, "seo")

    async def row(db, name):
        return (await db.execute(select(BrainSkill).where(BrainSkill.name == name))).scalar_one()

    async with session_factory()() as db:
        (await row(db, "headline-craft")).body = "an older built-in text"
        mine = await row(db, "on-page-basics")
        mine.body, mine.version = "the owner's own procedure", 2  # edited by the owner (version bumped, no built-in note)
        await db.commit()
    report = await activate(authed, "seo")
    assert "headline-craft" in report["skills"] and "on-page-basics" not in report["skills"]
    async with session_factory()() as db:
        assert "50-60 characters" in (await row(db, "headline-craft")).body
        assert (await row(db, "on-page-basics")).body == "the owner's own procedure"


async def test_room_autopilot_stop_and_website_changes(authed):
    from aentazo.core.db import session_factory
    from aentazo.models import ContentItem, Tenant
    from sqlalchemy import select

    assert (await authed.post(f"{API}/teams/seo/autopilot", json={"enabled": True})).status_code == 409, "not activated yet"
    await activate(authed, "seo")
    on = (await authed.post(f"{API}/teams/seo/autopilot", json={"enabled": True, "mode": "continuous", "every_minutes": 20})).json()
    assert {w["key"] for w in on["workflows"]} == {"seo_autopilot"}, "the room's autopilot workflow only: no duplicate work"
    assert all(w["trigger"] == "continuous" and w["every_minutes"] == 20 and w["enabled"] for w in on["workflows"])
    team = (await authed.get(f"{API}/teams/seo")).json()
    assert [w["key"] for w in team["workflows"] if w["autopilot"]] == ["seo_autopilot"]
    both = (await authed.post(f"{API}/teams/seo/autopilot", json={"enabled": True, "mode": "continuous", "every_minutes": 20,
                                                                   "workflows": ["seo_content_team", "seo_site_team"]})).json()
    assert {w["key"] for w in both["workflows"]} == {"seo_content_team", "seo_site_team"}, "an explicit choice is respected"
    again = (await authed.post(f"{API}/teams/seo/autopilot", json={"enabled": True, "mode": "continuous", "every_minutes": 20})).json()
    assert {w["key"]: w["enabled"] for w in again["workflows"]} == {"seo_autopilot": True, "seo_content_team": False, "seo_site_team": False}
    off = (await authed.post(f"{API}/teams/seo/autopilot", json={"enabled": False})).json()
    assert not any(w["enabled"] for w in off["workflows"])
    assert (await authed.post(f"{API}/teams/seo/stop")).json() == {"team": "seo", "stopped": 0}

    async with session_factory()() as db:
        tenant = (await db.execute(select(Tenant))).scalars().first()
        db.add(ContentItem(tenant_id=tenant.id, title="Held one", slug="held-one", status="draft",
                           quality={"passed": False, "checks": [{"key": "facts", "ok": False, "detail": "2 numbers have no source"}]}))
        db.add(ContentItem(tenant_id=tenant.id, title="Live one", slug="live-one", status="published",
                           publications=[{"connection_name": "Blog", "status": "published", "url": "https://x.example/live-one"}]))
        db.add(ContentItem(tenant_id=tenant.id, title="Rejected one", slug="rejected-one", status="rejected", reject_reason="Off brand"))
        await db.commit()
    changes = (await authed.get(f"{API}/teams/seo/changes")).json()
    by = {c["title"]: c for c in changes["items"]}
    assert by["Held one"]["state"] == "held" and "2 numbers have no source" in by["Held one"]["reason"]
    assert by["Live one"]["state"] == "published" and by["Live one"]["url"] == "https://x.example/live-one"
    assert by["Rejected one"]["state"] == "rejected" and by["Rejected one"]["reason"] == "Off brand"
    assert changes["counts"]["held"] == 1


async def test_fleet_shows_capacity_and_runs(authed):
    fleet = (await authed.get(f"{API}/ops/fleet")).json()
    assert fleet["runs"] == [] and fleet["counts"] == {"queued": 0, "running": 0, "awaiting_approval": 0}
    assert fleet["capacity"]["model_max_inflight"] >= 1 and fleet["model"]["provider"] == "mock"
    assert any("No worker" in a for a in fleet["advice"])


async def test_quick_settings_set_several_agents_at_once_and_version_them(authed):
    from aentazo.harness.registry import get_registry

    assert all(get_registry().teams[k].quick_settings for k in ROOMS_WITH_SETTINGS), "every room has simple settings"
    before = (await authed.get(f"{API}/teams/seo/settings")).json()
    assert before["activated"] is False and {f["key"] for f in before["fields"]} >= {"website", "topics_per_run", "max_words"}
    assert (await authed.put(f"{API}/teams/seo/settings", json={"values": {"max_words": 2000}})).status_code == 409

    report = await activate(authed, "seo")
    ids = {a["key"]: a["id"] for a in report["agents"]}
    out = (await authed.put(f"{API}/teams/seo/settings", json={"values": {"max_words": 2000, "tone": "friendly",
                                                                        "house_rules": "Never mention competitors."}})).json()
    assert set(out["changed"]) >= {"Blog Writer", "Quality & Fact Gate"} or len(out["changed"]) >= 2
    fields = {f["key"]: f for f in out["fields"]}
    assert fields["max_words"]["value"] == 2000 and fields["tone"]["value"] == "friendly"
    for key in ("blog_writer", "quality_fact_gate"):
        agent = (await authed.get(f"{API}/agents/{ids[key]}")).json()
        assert agent["config"]["max_words"] == 2000, f"{key} got the shared value"
        versions = (await authed.get(f"{API}/agents/{ids[key]}/versions")).json()["items"]
        assert versions[0]["note"] == "Quick settings", "a restorable version per agent"
    bad = await authed.put(f"{API}/teams/seo/settings", json={"values": {"nope": 1}})
    assert bad.status_code == 422


async def test_rooms_link_up_when_activated_later(authed):
    """SEO Autopilot uses the Web Scraper Room's Competitor Watch, so activating SEO already brings the competitor
    datasets and links the Topic Finder to them. Activating the Web Scraper Room later changes nothing."""
    seo = await activate(authed, "seo")
    assert "competitor_watch" in {a["key"] for a in seo["agents"]}
    ds = next(d for d in seo["datasets"] if d["slug"] == "scraper-competitor-topics")
    tf = next(a for a in seo["agents"] if a["key"] == "topic_finder")
    agent = (await authed.get(f"{API}/agents/{tf['id']}")).json()
    assert agent["config"]["competitor_topics_dataset"] == ds["id"]
    assert (await activate(authed, "scraper"))["linked"] == [], "already linked: nothing changes"


async def test_rooms_activated_before_an_update_get_the_new_workflows(authed):
    """Deploy path (cli bootstrap): a workspace that activated the SEO room before SEO Autopilot existed gets it, and
    nothing the client already has is touched."""
    from sqlalchemy import delete, select

    from aentazo.core.db import session_factory
    from aentazo.harness.install import sync_installed_rooms
    from aentazo.models import Pipeline

    await activate(authed, "seo")
    async with session_factory()() as db:
        await db.execute(delete(Pipeline).where(Pipeline.name == "SEO Autopilot"))
        content = (await db.execute(select(Pipeline).where(Pipeline.name == "SEO Content Team"))).scalar_one()
        content.description = "my own words"
        await db.commit()
    async with session_factory()() as db:
        lines = await sync_installed_rooms(db)
        await db.commit()
    assert any("SEO Autopilot" in line for line in lines), lines
    async with session_factory()() as db:
        names = {p.name: p for p in (await db.execute(select(Pipeline))).scalars()}
        assert "SEO Autopilot" in names and names["SEO Content Team"].description == "my own words"
        assert await sync_installed_rooms(db) == [], "second sync: nothing to add"


async def test_auto_setup_switches_city_features_off_for_a_product_site(authed, monkeypatch):
    """A SaaS site states no cities or courses: that is not 'setup incomplete'. The room is configured, the business
    profile is saved, and the room counts as ready afterwards."""
    from aentazo.api import teams as teams_api

    await authed.post(f"{API}/connections", json={"name": "Blog", "kind": "nextjs", "config": {
        "endpoint_url": "https://app.example.com/api/aentazo", "signing_secret": "s3cret-value-123"}})
    profile = {"website": "https://app.example.com", "site_type": "saas", "site_type_label": "Software / app product", "local": False,
               "cities": [], "courses": [], "topics": ["social media scheduling", "brand voice"], "summary": "Schedules social posts.",
               "features": {"city_pages": {"on": False, "why": "Your site is not city-based, so city pages are skipped"}}}

    async def saas(db, tenant, url):
        return {"ok": True, "error": None, "logs": [], "proposal": {"pages_read": 6, "cities": [], "courses": [], "seed_templates": [],
                                                                     "feeds": [], "profile": profile}}

    monkeypatch.setattr(teams_api, "_discover", saas)
    out = (await authed.post(f"{API}/teams/seo/auto-setup", json={})).json()
    assert out["status"] == "configured", out
    assert "not a city-based business" in out["message"] and "social media scheduling" in out["message"]
    again = (await authed.post(f"{API}/teams/seo/auto-setup", json={})).json()
    assert again["status"] == "ready"


async def test_existing_workflows_get_new_side_steps_and_agents_new_tools(authed):
    """Deploy path: a workspace whose SEO workflows predate 'Understand your business' gets that step inserted first,
    and a package agent gets a tool its newer version uses. Running the sync again changes nothing."""
    from sqlalchemy import select

    from aentazo.core.db import session_factory
    from aentazo.harness.install import sync_installed_rooms
    from aentazo.models import Agent, Pipeline

    await activate(authed, "seo")
    async with session_factory()() as db:
        bp = (await db.execute(select(Agent).where(Agent.kind == "business_profile"))).scalar_one()
        for p in (await db.execute(select(Pipeline))).scalars():
            p.steps = [s for s in p.steps if s.get("agent_id") != str(bp.id)]
        kw = (await db.execute(select(Agent).where(Agent.kind == "keyword_locale"))).scalar_one()
        kw.tools = [t for t in kw.tools if t != "workspace.profile"]
        await db.commit()
    async with session_factory()() as db:
        lines = await sync_installed_rooms(db)
        await db.commit()
    assert any("Understand your business" in line for line in lines), lines
    async with session_factory()() as db:
        pipes = {p.name: p for p in (await db.execute(select(Pipeline))).scalars()}
        for name in ("SEO Autopilot", "SEO Content Team"):
            assert pipes[name].steps[0]["agent_id"] == str(bp.id) and pipes[name].steps[0]["side_step"], name
            assert pipes[name].version == 2
        kw = (await db.execute(select(Agent).where(Agent.kind == "keyword_locale"))).scalar_one()
        assert "workspace.profile" in kw.tools
        assert await sync_installed_rooms(db) == [], "second sync: nothing to add"


async def test_sync_raises_a_package_agents_time_limit_to_the_newer_version(authed):
    from sqlalchemy import select

    from aentazo.core.db import session_factory
    from aentazo.harness.install import sync_installed_rooms
    from aentazo.harness.registry import get_registry
    from aentazo.models import Agent

    await activate(authed, "seo")
    async with session_factory()() as db:
        tf = (await db.execute(select(Agent).where(Agent.kind == "topic_finder"))).scalar_one()
        tf.limits = {"timeout_s": 900}
        await db.commit()
    async with session_factory()() as db:
        lines = await sync_installed_rooms(db)
        await db.commit()
    assert any("time limit 900s" in line for line in lines), lines
    async with session_factory()() as db:
        tf = (await db.execute(select(Agent).where(Agent.kind == "topic_finder"))).scalar_one()
        assert tf.limits["timeout_s"] == get_registry().get("topic_finder").budgets.timeout_s
