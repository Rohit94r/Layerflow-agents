"""Location & Geo SEO Manager ("geo_location") as its whole team (sitemap_read → @self) on the mocked dental clinic
smileclinic.example.com (based in Pune): every city page in the sitemap is checked with evidence and a fix, copy-paste
city pages are flagged as doorway risk, the cities the client serves get READY page plans with JSON-LD on the site's
own URL pattern, big cities only become suggestions, and the location sitemap carries timestamps. A SaaS site without
cities skips the step with the reason instead of failing."""

from __future__ import annotations

from aentazo.core.db import session_factory
from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.models import Tenant
from aentazo.seo import brand
from tests.agents.seo_team_helpers import dataset_rows, make_dataset, run_team, team_context
from tests.fixtures.geo_local import PAGES, SITE


async def save_profile(tenant, profile: dict) -> None:
    async with session_factory()() as db:
        t = await db.get(Tenant, tenant.id)
        t.settings = {**(t.settings or {}), "business_profile": profile}
        await db.commit()


def clinic_profile() -> dict:
    kit = brand.brand_kit([(f"{SITE}/", PAGES["/"])], brand="Smile Clinic")
    return {"site_type": "local_business", "site_type_label": "Local business", "local": True, "website": SITE, "brand": "Smile Clinic",
            "cities": ["pune"], "offerings": ["Dentist"], "brand_kit": kit, "platform": "nextjs", "answers": {"cities": ["pune"]}}


async def test_geo_location_checks_city_pages_plans_missing_ones_and_writes_the_sitemap(tenant):
    await save_profile(tenant, clinic_profile())
    spec = next(d for d in get_registry().teams["seo"].datasets if d["slug"] == "seo-locations")
    ds = await make_dataset(tenant, "seo-locations", spec["key_field"], spec["fields"], [])
    cfg = {"site_url": SITE, "target_cities": ["nagpur"], "locations_dataset": ds, "max_cities": 12}
    async with team_context(tenant, "geo_location", config=cfg, persist=True) as (rctx, c):
        out = await run_team(rctx, c)

    by_city = {o.data["city"]: o for o in out}
    assert {"pune", "mumbai", "nashik"} <= {k for k, o in by_city.items() if o.data["kind"] == "location_check"}
    for o in out:
        for f in o.data["findings"]:
            assert f["evidence"].strip() and f["fix"].strip()

    mumbai = {f["check"] for f in by_city["mumbai"].data["findings"]}
    assert {"city_in_title", "city_in_h1", "local_schema", "thin"} <= mumbai and by_city["mumbai"].data["status"] == "needs_fixes"
    assert "doorway_duplicate" in {f["check"] for f in by_city["nashik"].data["findings"]}, "the Pune text with the city swapped"
    pune = by_city["pune"].data
    assert not {"local_schema", "city_in_title", "map_or_geo", "nap_phone", "freshness"} & {f["check"] for f in pune["findings"]}

    nagpur = by_city["nagpur"].data
    assert nagpur["status"] == "planned" and nagpur["plan"]["status"] == "ready", "a city the client serves is ready to build"
    assert nagpur["url"] == f"{SITE}/locations/nagpur", "the site's own URL pattern is reused"
    assert nagpur["plan"]["jsonld"][0]["@type"] == "Service" and nagpur["plan"]["jsonld"][0]["areaServed"]["name"] == "Nagpur"
    assert "Nagpur" in nagpur["plan"]["title"] and nagpur["plan"]["missing"], "no office there: it lists the local detail it needs"
    delhi = by_city["delhi"].data
    assert delhi["status"] == "opportunity" and any("confirm" in m for m in delhi["plan"]["missing"]), "big cities are only suggested"

    sitemap = out[0].data["sitemap_xml"]
    assert f"<loc>{SITE}/locations/pune</loc>" in sitemap and "<lastmod>2026-11-02T00:00:00+00:00</lastmod>" in sitemap
    assert f"{SITE}/locations/nagpur" in sitemap and f"{SITE}/locations/delhi" not in sitemap, "only real and ready pages are listed"
    prompt = out[0].data["fix_prompt"]
    assert f"{SITE}/locations/mumbai" in prompt and "Next.js" in prompt and "sitemap-locations.xml" in prompt

    assert check_output(get_registry().get("geo_location"), out) == []
    assert [r["status"] for r in rctx.step["substeps"]] == ["succeeded", "succeeded"]
    assert "# Location pages" in rctx.outputs["report"]
    rows = {r["key"]: r for r in await dataset_rows(ds)}
    assert rows["mumbai"]["status"] == "needs_fixes" and rows["nagpur"]["status"] == "planned" and rows["delhi"]["status"] == "opportunity"


async def test_geo_location_skips_a_saas_site_without_cities(tenant):
    from aentazo.agents.seo import geo_location
    from aentazo.harness.budgets import Budget
    from aentazo.harness.context import AgentCall

    await save_profile(tenant, {"site_type": "saas", "site_type_label": "Software / app product", "local": False, "website": SITE})
    async with team_context(tenant, "geo_location", config={"site_url": SITE}) as (rctx, c):
        m = get_registry().get("geo_location")
        call = AgentCall(rctx=rctx, manifest=m, primary=m, config=c, budget=Budget(limits=m.budgets.as_dict(), label=m.name), shared={}, scratch={}, path="1.2")
        out = await geo_location.run(call, [])
    assert len(out) == 1 and out[0].data["kind"] == "location_skipped", "never a silent 0 items"
    assert "not city-based" in rctx.outputs["report"] and "Software / app product" in rctx.outputs["report"]
