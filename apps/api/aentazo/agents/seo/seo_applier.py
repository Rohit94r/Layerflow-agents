"""SEO Applier (@self): the final rule check of every item's SEO block (title, meta description, slug, canonical,
Open Graph) after metadata and the code patch step. Issues are stored on the block and the item is flagged; the
WordPress SEO fields are sent later by the publisher, never from here."""

from __future__ import annotations

from aentazo.harness.context import AgentCall
from aentazo.seo.meta import validate_seo
from aentazo.platform.flow import FlowItem


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    brand = str(call.setting("brand_name", "") or call.workspace_name)
    passed = 0

    async def check(item: FlowItem) -> FlowItem:
        nonlocal passed
        seo = item.data.get("seo")
        if not isinstance(seo, dict):
            item.data["seo_check"] = {"passed": False, "issues": ["No SEO block"]}
            call.flag(item, "seo_issues")
            return item
        issues = validate_seo(seo, brand=brand)
        seo["issues"] = issues
        if not isinstance(item.data.get("patch"), dict):
            # The code patch step was switched off (or skipped after an error): say so instead of leaving a gap.
            item.data["patch"] = {"status": "skipped", "files": [], "reason": "The code patch step did not run for this item"}
        patch = item.data["patch"]
        item.data["seo_check"] = {"passed": not issues, "issues": issues, "patch_status": patch.get("status"),
                                  "pr_url": patch.get("pr_url")}
        if issues:
            call.flag(item, "seo_issues")
        else:
            passed += 1
            if "seo_issues" in item.flags:
                item.flags.remove("seo_issues")
        await call.tool("content.save", item=item, summary=lambda cid: {"content_id": cid})
        return item

    out = await call.for_each(items, check, label="SEO check")
    await call.log(f"SEO block passes every rule for {passed} of {len(out)} item(s)")
    return out
