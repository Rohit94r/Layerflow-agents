"""meta_build: the SEO block of every item by rules (aentazo/seo/meta.py): title tag 30–60 characters and different
from the H1, meta description 140–158 with a concrete detail, 3–8 word slug matching the planned URL, canonical,
Open Graph and keywords. Existing JSON-LD is kept. No model: these are rules, not opinions."""

from __future__ import annotations

from aentazo.harness.context import AgentCall
from aentazo.seo.meta import build_seo
from aentazo.platform.flow import FlowItem


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    site = call.site_url()
    prefix = str(call.setting("path_prefix", "/blog"))
    brand = str(call.setting("brand_name", "") or call.workspace_name)
    preferred = [str(k) for k in call.setting("primary_keywords", [])]
    with_issues = 0

    async def build(item: FlowItem) -> FlowItem:
        nonlocal with_issues
        seo = build_seo(item, site_url=site, path_prefix=prefix, brand=brand, preferred_keywords=preferred)
        item.data["seo"] = seo
        if seo["issues"]:
            with_issues += 1
            await call.log(f"'{item.title[:60]}': " + "; ".join(seo["issues"][:3]), "warn")
        await call.tool("content.save", item=item, summary=lambda cid: {"content_id": cid})
        return item

    out = await call.for_each(items, build, label="SEO metadata")
    await call.log(f"SEO metadata for {len(out)} item(s)" + (f"; {with_issues} with issues to review" if with_issues else ", all within the rules"))
    return out
