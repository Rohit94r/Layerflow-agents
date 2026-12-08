"""Every room, every workflow: activate the room and run each workflow on the mocked internet. A step may pause for approval
or report that it has nothing to do (a room starts empty), but no step may crash."""

from __future__ import annotations

import pytest

from aentazo.harness.registry import get_registry
from aentazo.platform.net import set_fetcher_factory
from tests.conftest import make_fetcher
from tests.harness_helpers import activate

API = "/api/v1"


@pytest.fixture(autouse=True)
def _net():
    set_fetcher_factory(make_fetcher)
    yield
    set_fetcher_factory(None)


CASES = [(t.key, w.key) for t in get_registry().teams.values() for w in t.workflows]


@pytest.mark.parametrize(("team", "workflow"), CASES)
async def test_workflow_runs_without_crashing(authed, worker, team, workflow):
    report = await activate(authed, team, overrides={"keyword_locale": {"site_url": "https://facts.example.com", "cities": ["pune"],
                                                                       "courses": ["btech"], "seed_templates": ["best {course} colleges in {city}"]}}
                            if team == "seo" else {})
    pipe = next(p for p in report["pipelines"] if p["key"] == workflow)
    run = (await authed.post(f"{API}/pipelines/{pipe['id']}/run")).json()
    await worker.drain()
    run = (await authed.get(f"{API}/runs/{run['id']}")).json()
    bad = [(s.get("agent_name"), s["status"], s.get("error")) for s in run["steps"] if s["status"] == "failed"]
    assert run["status"] in ("succeeded", "awaiting_approval"), (run["status"], bad)
    assert not bad, bad
