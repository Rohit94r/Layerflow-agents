"""Golden reference: adding other rooms (Lead Generation) must never change the SEO Room. Values below were read from
config/teams/seo.yaml (agents, compositions, datasets, quick settings); if you change the SEO Room on purpose, update them here.
Workflows are owned by the room's workflow tests: here they only have to be valid and to use agents that exist."""

from __future__ import annotations

from aentazo.harness.registry import get_registry

AGENTS = ["business_profile", "site_crawler", "geo_location", "keyword_locale", "topic_finder", "blog_writer", "image_agent",
          "seo_applier", "schema_agent", "internal_linking", "publisher_verifier", "growth_advisor", "backlink_monitor", "video_maker", "content_refresher",
          "social_repurposer", "cannibalization_checker"]
COMPOSITIONS = {
    "business_profile": ["sitemap_read", "page_fetch", "html_extract", "@self"],
}
DATASETS = ["seo-keyword-map", "seo-page-plan", "seo-audit", "seo-local-facts", "seo-topic-ideas", "seo-gsc-opportunities",
            "seo-geo-audit", "seo-locations", "seo-live-checks", "seo-backlinks", "seo-link-targets"]
WORKFLOW_FLAGS = {"seo_autopilot": ("schedule", False, True)}  # the room's ONE workflow: trigger, require_approval, autopilot
QUICK_SETTINGS = ["website", "topics_per_run", "ideas_per_run", "feeds", "tone", "audience", "min_words", "max_words", "banned_phrases",
                  "house_rules", "approve_publish", "competitors", "max_pages", "target_cities", "backlink_competitors"]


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
    assert [w.key for w in t.workflows] == ["seo_autopilot"]
    assert {s["agent"] for w in t.workflows for s in w.steps} >= set(t.agents), "every SEO agent is in the autopilot"
    reg = get_registry()
    for w in t.workflows:
        for s in w.steps:
            assert reg.get(s["agent"] if isinstance(s, dict) else s).is_primary, w.key
    assert [q["key"] for q in t.quick_settings] == QUICK_SETTINGS
