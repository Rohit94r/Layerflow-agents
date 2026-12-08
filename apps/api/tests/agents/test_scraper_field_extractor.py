"""Structured Extractor ("field_extractor") as its whole team on the mocked shop: CSS rules first, JSON-LD for what the rules
did not find, the model only for what is still empty and only with values the page shows; row mode; crawl → extract chaining."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.platform.flow import FlowItem
from tests.agents.scraper_helpers import room_dataset
from tests.agents.seo_team_helpers import dataset_rows, run_team, team_context
from tests.fixtures.scraper_site import SHOP

RULES = "price | .price\nsku | .sku"


async def test_rules_then_structured_data_then_grounded_model(tenant):
    ds = await room_dataset(tenant, "scraper", "scraper-extracted-rows")
    cfg = {"start_urls": [f"{SHOP}/product/1", f"{SHOP}/product/2"], "selectors": RULES, "extract_fields": ["sku", "brand", "warranty"],
           "records_dataset": ds}
    async with team_context(tenant, "field_extractor", config=cfg, persist=True) as (rctx, config):
        out = await run_team(rctx, config)
    assert len(out) == 2
    p1 = next(o for o in out if o.url.endswith("/product/1")).data
    assert p1["price"] == 1999 and p1["sku"] == "SKU-100"
    assert p1["brand"] == "Acme" and "brand: JSON-LD" in p1["field_sources"], "published structured data fills what the rules did not"
    assert "price: css" in p1["field_sources"]
    assert "warranty" in p1["missing_fields"], "never invented: the page does not say"
    assert p1["source_url"] == f"{SHOP}/product/1" and p1["key"] == f"{SHOP}/product/1"
    assert check_output(get_registry().get("field_extractor"), out) == []
    assert [s["key"] for s in rctx.step["substeps"]] == ["url_source", "page_fetch", "html_extract", "selector_extract", "ai_extract", "field_extractor"]
    rows = await dataset_rows(ds)
    assert {r["key"] for r in rows} == {f"{SHOP}/product/1", f"{SHOP}/product/2"} and all(r["source_url"] for r in rows)
    assert "Field coverage" in rctx.outputs["report"]


async def test_row_selector_makes_one_row_per_card_and_key_field(tenant):
    cfg = {"start_urls": [f"{SHOP}/products"], "row_selector": ".card", "selectors": "name | .name\nprice | .price\nlink | .name | href",
           "key_field": "name", "include_structured": False}
    async with team_context(tenant, "field_extractor", config=cfg) as (rctx, config):
        out = await run_team(rctx, config)
    assert [o.data["name"] for o in out] == ["Product 1", "Product 2"]
    assert [o.data["key"] for o in out] == ["Product 1", "Product 2"]
    assert out[0].data["link"] == f"{SHOP}/product/1" and out[0].data["price"] == 199 and out[1].data["row_index"] == 2


async def test_pages_from_the_previous_step_win_and_nothing_configured_is_not_a_crash(tenant):
    cfg = {"start_urls": [f"{SHOP}/about"], "selectors": "heading | h1"}
    items = [FlowItem(title="p", url=f"{SHOP}/product/2", data={"url": f"{SHOP}/product/2"})]
    async with team_context(tenant, "field_extractor", config={**cfg, "include_structured": False}) as (rctx, config):
        out = await run_team(rctx, config, items)
    assert [o.url for o in out] == [f"{SHOP}/product/2"] and out[0].data["heading"] == "Product 2"

    async with team_context(tenant, "field_extractor", config={}) as (rctx, config):
        assert await run_team(rctx, config) == []
