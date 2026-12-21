"""Golden reference: adding other rooms (Lead Generation) must never change the SEO Room. Values below were read from
config/teams/seo.yaml when the Lead Generation Room was added; if you change the SEO Room on purpose, update them here."""

from __future__ import annotations

from aentazo.harness.registry import get_registry

AGENTS = ["business_profile", "site_crawler", "geo_location", "keyword_locale", "topic_finder", "blog_writer", "image_agent",
          "seo_applier", "schema_agent", "internal_linking", "publisher_verifier", "growth_advisor"]
COMPOSITIONS = {
    "business_profile": ["sitemap_read", "page_fetch", "html_extract", "@self"],
}
DATASETS = ["seo-keyword-map", "seo-page-plan", "seo-audit", "seo-local-facts", "seo-topic-ideas", "seo-gsc-opportunities",
            "seo-geo-audit", "seo-locations", "seo-live-checks"]
WORKFLOW_AGENTS = {
    "seo_autopilot": ["business_profile", "site_crawler", "geo_location", "competitor_watch", "keyword_locale", "topic_finder", "blog_writer",
                      "image_agent", "seo_applier", "schema_agent", "internal_linking", "quality_fact_gate", "publisher_verifier",
                      "growth_advisor"],
    "seo_content_team": ["business_profile", "geo_location", "keyword_locale", "topic_finder", "blog_writer", "image_agent", "seo_applier",
                         "schema_agent", "internal_linking", "quality_fact_gate", "publisher_verifier", "growth_advisor"],
    "seo_site_team": ["site_crawler", "geo_location", "seo_applier", "schema_agent", "internal_linking", "growth_advisor"],
}
WORKFLOW_FLAGS = {"seo_autopilot": ("manual", False, True), "seo_content_team": ("manual", True, False),
                  "seo_site_team": ("schedule", True, False)}  # trigger, require_approval, autopilot
QUICK_SETTINGS = ["website", "topics_per_run", "ideas_per_run", "feeds", "tone", "audience", "min_words", "max_words", "banned_phrases",
                  "house_rules", "approve_publish", "competitors", "max_pages", "target_cities"]


def _seo():
    team = next((t for t in get_registry().ordered_teams() if t.key == "seo"), None)
    assert team is not None, get_registry().problems
    return team


def test_seo_room_agents_and_order_are_unchanged():
    t = _seo()
    assert list(t.agents) == AGENTS
    assert t.name == "SEO Room"


def test_seo_room_is_listed_first():
    assert get_registry().ordered_teams()[0].key == "seo"


def test_seo_room_compositions_are_unchanged():
    t = _seo()
    assert list(t.compositions) == AGENTS
    for key, uses in COMPOSITIONS.items():
        assert [s.use for s in t.compositions[key]] == uses
    assert [s.use for s in t.compositions["site_crawler"]] == ["sitemap_read", "page_fetch", "geo_audit", "@self"]
    assert [s.use for s in t.compositions["geo_location"]] == ["sitemap_read", "@self"]
    assert t.compositions["site_crawler"][2].on_error == "skip"


def test_seo_room_datasets_workflows_and_quick_settings_are_unchanged():
    t = _seo()
    assert [d["slug"] for d in t.datasets] == DATASETS
    assert {w.key for w in t.workflows} == set(WORKFLOW_AGENTS)
    for w in t.workflows:
        assert [s["agent"] if isinstance(s, dict) else s for s in w.steps] == WORKFLOW_AGENTS[w.key]
        assert (w.trigger, w.require_approval, w.autopilot) == WORKFLOW_FLAGS[w.key]
    steps = {s["agent"]: s for s in next(w for w in t.workflows if w.key == "seo_autopilot").steps}
    assert steps["publisher_verifier"]["overrides"] == {"approve_publish": False}
    assert [q["key"] for q in t.quick_settings] == QUICK_SETTINGS
