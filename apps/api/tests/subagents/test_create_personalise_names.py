"""personalise_names: first name and short company name, never guessed."""

from __future__ import annotations

import pytest

from aentazo.harness.contracts import check_output
from aentazo.leads.names import company_short, first_name
from aentazo.platform.flow import FlowItem
from tests.agents.seo_team_helpers import dataset_rows, make_dataset
from tests.agents.ops_helpers import leads_fields
from tests.harness_helpers import agent_call, run_agent


@pytest.mark.parametrize("name,email,expected", [
    ("Riya Sharma", None, "Riya"), ("Dr. Riya Sharma", None, "Riya"), ("Mrs. Priya Nair", None, "Priya"), ("Prof. Amit Rao", None, "Amit"),
    ("Mr Amit", None, "Amit"), ("Sharma, Riya", None, "Riya"), ("Sharma, Dr. Riya", None, "Riya"), ("RIYA SHARMA", None, "Riya"),
    ("riya sharma", None, "Riya"), ("Dsouza, Maria", None, "Maria"), ("D'Souza Anita", None, "D'Souza"), ("McDonald Ian", None, "McDonald"),
    ("MCDONALD IAN", None, "McDonald"), ("O'BRIEN PAT", None, "O'Brien"), ("Anne-Marie Joshi", None, "Anne-Marie"),
    ("ANNE-MARIE JOSHI", None, "Anne-Marie"), ("  Riya   Sharma ", None, "Riya"), ("John Smith Jr.", None, "John"),
    (None, "riya.sharma@brightpath.example", "Riya"), ("", "amit_rao@x.example", "Amit"),
    # never invented
    (None, "riya@brightpath.example", ""), (None, "info@brightpath.example", ""), (None, "sales.team@x.example", ""),
    (None, "r.sharma@x.example", ""), (None, "riya.sharma2@x.example", ""), (None, None, ""), ("", "", ""),
    ("Admissions Team", "riya.sharma@x.example", ""), ("J. Smith", None, ""), ("riya@x.example", None, ""), ("12345", None, ""),
    ("Dr.", None, ""), ("Info", None, ""),
])
def test_first_name(name, email, expected):
    assert first_name(name, email) == expected


def test_nicknames_only_when_switched_on():
    assert first_name("William Hart") == "William" and first_name("William Hart", nicknames=True) == "Will"
    assert first_name("Riya Sharma", nicknames=True) == "Riya"


@pytest.mark.parametrize("company,expected", [
    ("Acme Pvt. Ltd.", "Acme"), ("ACME SOLUTIONS PVT. LTD.", "Acme"), ("The Bright Path Private Limited", "Bright Path"),
    ("Bright Path LLP", "Bright Path"), ("Zed Labs, Inc.", "Zed Labs"), ("Foo & Co.", "Foo"), ("Müller GmbH", "Müller"),
    ("BRIGHT PATH LTD", "Bright Path"), ("KPMG LLP", "KPMG"), ("IBM Corp.", "IBM"), ("Acme Limited Liability Company", "Acme"),
    ("Midtown Dental Group", "Midtown Dental"), ("Alpha Services", "Alpha"), ("Group", "Group"), ("The Group Ltd", "Group"),
    ("Smith & Associates LLP", "Smith"), ("Ltd", ""), ("", ""), (None, ""), ("TATA CONSULTANCY", "Tata Consultancy"),
    ("  The  Corner   Shop  ", "Corner Shop"), ("McKinsey & Company", "McKinsey"),
])
def test_company_short(company, expected):
    assert company_short(company) == expected


async def test_personalise_names_upserts_and_does_not_invent(tenant):
    ds = await make_dataset(tenant, "leads", "lead_id", leads_fields(), [])
    items = [FlowItem(title="a", data={"lead_id": "ld_1", "name": "SHARMA, RIYA", "company": "ACME PVT. LTD.", "email": "x@acme.example",
                                       "score": 10, "category": "cold"}),
             FlowItem(title="b", data={"lead_id": "ld_2", "name": "Info Desk", "company": "Info Desk", "email": "info@z.example"}),
             FlowItem(title="no id", data={"name": "Skip Me"})]
    async with agent_call(tenant, "personalise_names", config={"leads_dataset": ds}, persist=True) as call:
        out = await run_agent(call, items)
    assert out[0].data["first_name"] == "Riya" and out[0].data["company_short"] == "Acme"
    assert out[1].data["first_name"] == "" and out[1].data["company_short"] == "", "company == name is not a company"
    assert out[0].data["score"] == 10 and out[0].data["category"] == "cold"
    assert "first_name" not in out[2].data
    rows = {r["lead_id"]: r for r in await dataset_rows(ds)}
    assert rows["ld_1"]["first_name"] == "Riya" and rows["ld_1"]["company_short"] == "Acme"
    assert not rows["ld_2"].get("first_name")
    assert check_output(call.manifest, out[:2]) == []
