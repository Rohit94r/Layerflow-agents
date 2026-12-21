"""Train SEO Room readiness: the pure calculation and the server-side gates (API)."""

from __future__ import annotations

from aentazo.platform.training import advice, blockers, compute_training

FULL = {"business_name": "Acme Plumbing", "business_type": "local service", "services": ["Drain repair"], "usp": "Same-day", "ideal_customer": "Homeowners",
        "pain_points": "Leaks", "tone": "friendly", "goals": ["leads"], "primary_keywords": ["plumber pune"], "secondary_keywords": ["drain repair"],
        "avoid_keywords": ["cheap"], "competitors": ["rival.example.com"], "cities": ["Pune"], "countries": ["India"], "languages": ["English"],
        "publish_frequency": "weekly", "approve_publish": True, "sitemap_url": "https://acme.example.com/sitemap.xml"}
KIT = {"brand_kit": {"colors": {"primary": "#112233"}, "fonts": {"heading": "Inter"}, "logo": {"url": "https://x/logo.png"},
                     "contacts": {"address": "1 Main St", "phones": ["+91 1"]}}, "local": True}


def run(**kw):
    base = dict(website="https://acme.example.com", answers=FULL, profile=KIT, asset_kinds=["brand_logo", "site_image", "image_template", "blog_template"],
                connection_kinds=["wordpress", "google_search_console"], crawl_consent=True, automation={"frequency": "weekly"}, memory_count=2)
    base.update(kw)
    return compute_training(**base)


def test_fully_trained_workspace_is_ready_at_100():
    r = run()
    assert r["status"] == "ready" and r["percent"] == 100 and r["blocking"] == []
    assert all(i["ok"] for i in r["items"] if i["applies"])


def test_empty_workspace_needs_training_and_every_gap_has_a_fix():
    r = compute_training(website=None, answers={}, profile=None, asset_kinds=[], connection_kinds=[], crawl_consent=False, automation=None, memory_count=0)
    assert r["status"] == "needs_training" and r["percent"] == 0
    assert {b["key"] for b in r["blocking"]} == {"business_name", "website", "primary_keywords", "publish_connection", "crawl_consent"}
    assert all(i["fix"] and i["fix"]["href"] for i in r["items"] if not i["ok"]), "no dead end: each missing item says where to fix it"
    assert {g["key"] for g in r["groups"]} == {"business", "brand", "keywords", "location", "publishing", "measurement", "memory"}


def test_location_blocks_only_for_a_local_business():
    local = run(answers={**FULL, "cities": [], "countries": [], "markets": []})
    assert "service_areas" in {b["key"] for b in local["blocking"]} and local["local_business"]
    online = run(answers={k: v for k, v in FULL.items() if k not in ("cities", "countries", "business_type")}, profile={**KIT, "local": False})
    assert "service_areas" not in {b["key"] for b in online["blocking"]} and not online["local_business"]


def test_publish_connection_blocks_only_when_publishing_is_required():
    r = run(connection_kinds=["google_search_console"])
    assert [b["key"] for b in blockers(r)] == ["publish_connection"]
    assert blockers(r, need_publish=False) == []


def test_a_non_publishing_connection_does_not_count_as_a_site():
    assert run(connection_kinds=["slack", "dataforseo"])["blocking"][0]["key"] == "publish_connection"


def test_publish_rule_label_shows_the_threshold_and_the_mode():
    assert run(automation={"auto_publish": True, "frequency": "weekly"})["publish"] == {"auto_publish": True, "threshold": 75, "label": "Auto-publish ON (75+ only)"}
    assert run(automation={"auto_publish": True, "auto_publish_min_score": 85})["publish"]["label"] == "Auto-publish ON (85+ only)"
    assert run(automation={"auto_publish": False})["publish"]["label"] == "Approval required"


def test_advice_is_ordered_by_impact_and_never_claims_results():
    r = compute_training(website="https://a.example.com", answers={"business_name": "A"}, profile=None, asset_kinds=[], connection_kinds=[],
                         crawl_consent=True, automation=None, memory_count=0)
    items = advice(r, held=2)
    assert items[0]["impact"] == "critical" and [i["impact"] for i in items] == sorted((i["impact"] for i in items), key=["critical", "high", "medium"].index)
    assert any("held for review" in i["title"] for i in items)
    assert not any(w in " ".join(i["why"] for i in items).lower() for w in ("will rank", "guarantee", "#1"))
