"""lead_extract: only business contacts the pages publish (JSON-LD, listing cards, the page's own contact line);
free webmail dropped when business_only; every contact keeps its source URL and capture time."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.platform.flow import FlowItem
from tests.fixtures.ops import LEADS, LEADS_ALPHA, LEADS_BETA, LEADS_DIRECTORY
from tests.harness_helpers import agent_call, run_agent


async def test_lead_extract_reads_published_business_contacts(tenant):
    pages = {f"{LEADS}/directory": LEADS_DIRECTORY, f"{LEADS}/org/alpha": LEADS_ALPHA, f"{LEADS}/org/beta": LEADS_BETA}
    items = [FlowItem(title=u, url=u, data={"fetched": True}) for u in pages]
    items.append(FlowItem(title="blocked", url=f"{LEADS}/private/members", data={"fetched": False}))
    async with agent_call(tenant, "lead_extract", config={"business_only": True}) as call:
        call.scratch["html"] = dict(pages)
        out = await run_agent(call, items)
    names = [o.data["name"] for o in out]
    assert sorted(names) == ["Alpha Coaching", "Alpha Coaching", "Beta Academy", "Gamma Tutors"], names
    gamma = next(o.data for o in out if o.data["name"] == "Gamma Tutors")
    assert gamma["email"] is None and gamma["phone"] == "+919820011111", "the gmail address is a personal mailbox"
    beta = next(o.data for o in out if o.data["name"] == "Beta Academy")
    assert beta["email"] == "contact@betaacademy.example" and beta["phone"] == "+912025678900" and beta["found_by"] == "page"
    alpha_ld = next(o.data for o in out if o.data["found_by"] == "json-ld")
    assert alpha_ld["email"] == "info@alphacoaching.example" and alpha_ld["city"] == "Pune"
    assert all(o.data["source"] == "public_page" and o.data["source_url"] in pages and o.data["captured_at"] for o in out)
    assert not any("leaked" in str(o.data.get("email")) for o in out), "pages that were not fetched are never read"
    assert check_output(call.manifest, out) == []
