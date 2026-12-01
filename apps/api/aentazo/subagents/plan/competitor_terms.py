"""competitor_terms: distinctive 1–2 word terms on competitor pages (TF-IDF across the pages) added to the keyword
list as unclustered ideas. Public pages only, fetched through the polite fetcher (robots.txt respected)."""

from __future__ import annotations

from aentazo.harness.context import AgentCall
from aentazo.seo.locale import norm_keyword
from aentazo.platform.extract import page_text
from aentazo.platform.flow import FlowItem
from aentazo.platform.kinds.keyword_researcher import tfidf_terms
from aentazo.services.fetcher import FetchError


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    urls = [u.strip() for u in call.setting("competitor_urls", []) or [] if isinstance(u, str) and u.strip()]
    if not urls:
        call.notes.append("No competitor pages configured; nothing to compare")
        return items
    docs = []
    for url in urls[:20]:
        await call.check_cancel()
        try:
            res = await call.tool("web.fetch", summary=lambda r: {"status": r.status, "bytes": r.size}, url=url, robots=True)
        except FetchError as exc:
            await call.log(f"Could not read {url}: {exc}", "warn")
            continue
        if res.status < 400:
            docs.append(page_text(res.text))
    if not docs:
        await call.log("No competitor page could be read; keyword list unchanged", "warn")
        return items
    seen = {norm_keyword(str(it.data.get("keyword") or it.title)) for it in items}
    added = []
    for term, score in tfidf_terms(docs, top=int(call.setting("competitor_terms", 25))):
        kw = norm_keyword(term)
        if kw in seen:
            continue
        seen.add(kw)
        added.append(FlowItem(title=kw, text=kw, data={"keyword": kw, "city": None, "course": None, "modifier": None, "template": None,
                                                       "source": "competitor", "tfidf": round(float(score), 4)}))
    await call.log(f"{len(added)} distinctive term(s) from {len(docs)} competitor page(s)")
    return [*items, *added]
