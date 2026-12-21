"""Backlink Monitor ("backlink_monitor"): the site's referring domains from DataForSEO (mocked) classified by rules as
new / lost / risky, plus the sites that link to competitors but not to the site. Honest when DataForSEO is not set up."""

from __future__ import annotations

import json

from aentazo.core.db import session_factory
from aentazo.core.security import encrypt_secret
from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.models import Connection
from aentazo.platform import connections
from aentazo.platform.dataforseo import bare_domain
from tests.agents.seo_team_helpers import dataset_rows, make_dataset
from tests.fixtures import dataforseo as fx
from tests.harness_helpers import agent_call, run_agent


def spec(slug: str) -> dict:
    return next(d for d in get_registry().teams["seo"].datasets if d["slug"] == slug)


async def connect(tenant, password: str = fx.PASSWORD) -> None:
    async with session_factory()() as db:
        db.add(Connection(tenant_id=tenant.id, name="DataForSEO", kind="dataforseo", config={"login": fx.LOGIN},
                          secrets_enc=encrypt_secret(json.dumps({"password": password}))))
        await db.commit()


async def datasets(tenant) -> tuple[str, str]:
    a, b = spec("seo-backlinks"), spec("seo-link-targets")
    return (await make_dataset(tenant, "seo-backlinks", a["key_field"], a["fields"], []),
            await make_dataset(tenant, "seo-link-targets", b["key_field"], b["fields"], []))


def test_bare_domain():
    assert bare_domain("https://www.Example.com/path?x=1") == "example.com"
    assert bare_domain("blog.example.com") == "blog.example.com"
    assert bare_domain("") == ""


async def test_not_connected_says_so_and_does_nothing(tenant):
    async with agent_call(tenant, "backlink_monitor", config={"target_domain": "mysite.example"}) as call:
        out = await run_agent(call)
    assert out == [] and any("DataForSEO" in n for n in call.notes)
    assert call.shared["backlinks"] == {"connected": False}


async def test_new_lost_risky_and_competitor_gap(tenant):
    fx.CALLS.clear()
    await connect(tenant)
    bl, targets = await datasets(tenant)
    cfg = {"target_domain": "https://www.mysite.example/", "competitor_domains": ["rival-one.example", "rival-two.example", "mysite.example"],
           "backlinks_dataset": bl, "opportunities_dataset": targets}
    async with agent_call(tenant, "backlink_monitor", config=cfg, persist=True) as call:
        out = await run_agent(call)

    assert check_output(get_registry().get("backlink_monitor"), out) == []
    summary = out[0].data
    assert summary["kind"] == "summary" and summary["domain"] == "mysite.example"
    assert (summary["healthy"], summary["new"], summary["risky"], summary["lost"]) == (1, 1, 1, 1)

    by_kind = {k: {o.data["domain"] for o in out if o.data["kind"] == k} for k in ("risky", "lost", "new", "opportunity")}
    assert by_kind["risky"] == {"spammy-links.example"} and by_kind["lost"] == {"old-dir.example"} and by_kind["new"] == {"fresh-blog.example"}
    assert by_kind["opportunity"] == {"edu-portal.example", "college-list.example"}, "needs 2 competitors, not already linking, not spam, rank high enough"
    first_target = next(o for o in out if o.data["kind"] == "opportunity")
    assert first_target.data["domain"] == "edu-portal.example" and first_target.data["priority"] == 75

    rows = {r["key"]: r for r in await dataset_rows(bl)}
    assert {k: v["status"] for k, v in rows.items()} == {"big-news.example": "healthy", "fresh-blog.example": "new", "spammy-links.example": "risky",
                                                          "old-dir.example": "lost"}
    t = {r["key"]: r for r in await dataset_rows(targets)}
    assert set(t) == {"edu-portal.example", "college-list.example"} and t["edu-portal.example"]["competitor_count"] == 2
    assert call.shared["backlinks"]["connected"] is True and call.shared["backlinks"]["targets"] == 2
    assert {c["target"] for c in fx.CALLS} == {"mysite.example", "rival-one.example", "rival-two.example"}, "its own domain is never a competitor"


async def test_one_competitor_lowers_the_bar_and_spend_cap_stops_paid_calls(tenant):
    fx.CALLS.clear()
    await connect(tenant)
    async with agent_call(tenant, "backlink_monitor", config={"target_domain": "mysite.example", "competitor_domains": ["rival-one.example"]}) as call:
        out = await run_agent(call)
    assert {o.data["domain"] for o in out if o.data["kind"] == "opportunity"} == {"edu-portal.example", "college-list.example"}

    fx.CALLS.clear()
    cfg = {"target_domain": "mysite.example", "competitor_domains": ["rival-one.example", "rival-two.example"], "max_spend_usd": 0.05}
    async with agent_call(tenant, "backlink_monitor", config=cfg) as call:
        out = await run_agent(call)
    assert {c["target"] for c in fx.CALLS} == {"mysite.example", "rival-one.example"}, "each mocked call costs $0.02; the cap stops before rival two"
    assert any("Spending cap" in n and "rival-two.example" in n for n in call.notes)


async def test_connection_test_checks_login_and_balance(tenant):
    from aentazo.services.fetcher import Fetcher
    from tests.conftest import make_fetcher

    await connect(tenant)
    async with session_factory()() as db:
        from sqlalchemy import select

        from aentazo.models import Tenant

        conn = (await db.execute(select(Connection).where(Connection.kind == "dataforseo"))).scalar_one()
        t = await db.get(Tenant, tenant.id)
        fetcher: Fetcher = make_fetcher()
        try:
            ok = await connections.test_connection(db, t, conn, fetcher)
            assert ok["ok"] and "4.25" in ok["detail"]
            await connect(tenant, password="wrong")
            bad = (await db.execute(select(Connection).where(Connection.kind == "dataforseo").order_by(Connection.created_at.desc()))).scalars().first()
            res = await connections.test_connection(db, t, bad, fetcher)
            assert not res["ok"] and "login" in res["detail"].lower()
        finally:
            await fetcher.close()
