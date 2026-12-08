"""selector_extract: CSS rules, structured data fallback, row mode, bad rules reported, fields_complete for the model step."""

from __future__ import annotations

from aentazo.platform.flow import FlowItem
from aentazo.scraper.rules import parse_rules
from tests.harness_helpers import agent_call, run_agent

HTML = ('<html><head><script type="application/ld+json">{"@type":"Product","name":"Widget","brand":{"name":"Acme"}}</script></head>'
        '<body><h1>Widget</h1><span class="p">$1,200.50</span><ul><li class="t">a</li><li class="t">b</li></ul>'
        '<a class="more" href="/more">more</a></body></html>')


def page():
    return FlowItem(title="Widget", url="https://x.example.com/w", data={"fetched": True})


async def test_rules_then_structured_and_fields_complete(tenant):
    cfg = {"selectors": "price | .p\ntags | .t | | many\nlink | a.more | href\nbad | ((", "extract_fields": ["price", "brand"]}
    async with agent_call(tenant, "selector_extract", config=cfg, primary="field_extractor") as call:
        call.scratch["html"] = {"https://x.example.com/w": HTML}
        out = await run_agent(call, [page()])
    d = out[0].data
    assert d["rule_fields"]["price"] == 1200.5 and d["rule_fields"]["tags"] == ["a", "b"] and d["rule_fields"]["link"] == "https://x.example.com/more"
    assert d["rule_fields"]["brand"] == "Acme" and d["field_sources"]["brand"] == "JSON-LD" and d["fields_complete"] is True
    assert any("invalid CSS selector" in n for n in call.notes)


async def test_missing_field_stays_incomplete_for_the_model(tenant):
    async with agent_call(tenant, "selector_extract", config={"selectors": "price | .p", "extract_fields": ["warranty"]}, primary="field_extractor") as call:
        call.scratch["html"] = {"https://x.example.com/w": HTML}
        out = await run_agent(call, [page()])
    assert out[0].data["fields_complete"] is False and "warranty" not in out[0].data["rule_fields"]


def test_rule_parsing_accepts_json_and_lines():
    rules, problems = parse_rules('[{"field": "Unit Price", "selector": ".p", "attr": "text"}, {"field": "x"}]')
    assert [r["field"] for r in rules] == ["unit_price"] and len(problems) == 1
