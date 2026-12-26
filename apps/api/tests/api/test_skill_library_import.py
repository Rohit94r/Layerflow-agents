"""Skill library ("Upskill this room") and skill import from a repository: real API calls, mocked GitHub (tests/fixtures/github.py)."""

from __future__ import annotations

import pytest

from aentazo.platform.net import set_fetcher_factory
from tests.conftest import make_fetcher

API = "/api/v1"


@pytest.fixture(autouse=True)
def _mock_web():
    set_fetcher_factory(make_fetcher)
    yield
    set_fetcher_factory(None)


async def _skills(authed) -> dict[str, dict]:
    return {s["name"]: s for s in (await authed.get(f"{API}/brain/skills")).json()["items"]}


async def test_library_lists_every_room_playbook_and_upskills_a_room(authed):
    lib = (await authed.get(f"{API}/brain/skills/library")).json()
    rooms = {i["room"] for i in lib["items"]}
    assert {"seo", "images", "content"} <= rooms and lib["installed"] == 0
    images = [i for i in lib["items"] if i["room"] == "images"]
    assert images and all(i["agents"] for i in images)

    r = await authed.post(f"{API}/brain/skills/library/install", json={"room": "images"})
    assert r.status_code == 200 and sorted(r.json()["installed"]) == sorted(i["name"] for i in images)
    mine = await _skills(authed)
    assert all(mine[i["name"]]["status"] == "active" and mine[i["name"]]["source"] == "library" for i in images)
    again = (await authed.post(f"{API}/brain/skills/library/install", json={"room": "images"})).json()
    assert again["installed"] == [] and {s["reason"] for s in again["skipped"]} == {"Already installed"}
    state = (await authed.get(f"{API}/brain/skills/library", params={"room": "images"})).json()
    assert state["installed"] == state["total"] == len(images)

    name = images[0]["name"]
    assert (await authed.delete(f"{API}/brain/skills/{name}")).status_code == 204
    back = (await authed.post(f"{API}/brain/skills/library/install", json={"names": [name]})).json()
    assert "installed" in back, back
    assert back["installed"] == [name] and (await _skills(authed))[name]["status"] == "active", "an archived playbook can be brought back"
    assert (await authed.post(f"{API}/brain/skills/library/install", json={})).status_code == 422


async def test_import_every_skill_of_a_github_repository(authed):
    r = await authed.post(f"{API}/brain/skills/import", json={"url": "https://github.com/acme/seo-skills/tree/main/skills", "agents": ["seo_applier"]})
    assert r.status_code == 200, r.text
    out = r.json()
    names = {i["name"] for i in out["imported"]}
    assert names == {"meta-writer", "faq-builder", "long-one"} and out["found"] == 4, out
    assert next(s for s in out["skipped"] if s["name"] == "evil")["reason"].startswith("Not saved"), "prompt injection is refused"
    assert next(i for i in out["imported"] if i["name"] == "long-one")["shortened"] is True
    mine = await _skills(authed)
    assert mine["meta-writer"]["agents"] == ["seo_applier"] and mine["meta-writer"]["source"] == "import" and mine["meta-writer"]["status"] == "active"
    assert mine["meta-writer"]["title"] == "Meta writer" and "140-155" in mine["meta-writer"]["body"]
    assert "Shortened on import" in mine["long-one"]["body"]

    again = (await authed.post(f"{API}/brain/skills/import", json={"url": "https://github.com/acme/seo-skills/tree/main/skills"})).json()
    assert again["imported"] == [] and "meta-writer" in {s["name"] for s in again["skipped"]}
    upd = (await authed.post(f"{API}/brain/skills/import", json={"url": "https://github.com/acme/seo-skills/blob/main/skills/meta-writer/SKILL.md",
                                                                  "replace": True})).json()
    assert upd["updated"] == ["meta-writer"]


async def test_import_a_plain_playbook_folder_a_whole_repo_and_a_raw_file(authed):
    out = (await authed.post(f"{API}/brain/skills/import", json={"url": "https://github.com/acme/seo-skills/tree/main/playbooks"})).json()
    assert [i["name"] for i in out["imported"]] == ["local-pages"], "README files are not skills"
    whole = (await authed.post(f"{API}/brain/skills/import", json={"url": "https://github.com/acme/seo-skills"})).json()
    assert whole["found"] == 4, "a repository with SKILL.md files imports only those"
    raw = (await authed.post(f"{API}/brain/skills/import", json={"url": "https://docs.example.com/guides/alt-text.md"})).json()
    assert [i["name"] for i in raw["imported"]] == ["alt-text"]
    assert (await _skills(authed))["alt-text"]["title"] == "Alt text guide"


async def test_import_refuses_bad_links_and_unknown_agents(authed):
    bad = await authed.post(f"{API}/brain/skills/import", json={"url": "http://github.com/acme/seo-skills"})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "bad_url"
    missing = await authed.post(f"{API}/brain/skills/import", json={"url": "https://github.com/acme/nothing-here"})
    assert missing.json()["error"]["code"] == "not_found"
    agent = await authed.post(f"{API}/brain/skills/import", json={"url": "https://github.com/acme/seo-skills", "agents": ["nope"]})
    assert agent.json()["error"]["code"] == "unknown_agent"
