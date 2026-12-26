"""The Lead room's built-in playbooks (config/skills/leads): every one names agents of the room and credits its source."""

from __future__ import annotations

from pathlib import Path

from aentazo.harness.install import _playbook
from aentazo.harness.registry import get_registry

FOLDER = Path(__file__).resolve().parents[4] / "config" / "skills" / "leads"


def test_every_playbook_belongs_to_room_agents_and_imported_ones_credit_their_source():
    team = get_registry().teams["leads"]
    files = sorted(FOLDER.glob("*.md"))
    assert len(files) >= 15
    for path in files:
        pb = _playbook(path)
        assert pb and pb["title"] and pb["body"], path.name
        assert pb["agents"] and set(pb["agents"]) <= set(team.agents), (path.name, pb["agents"])
        if pb["description"].startswith("From "):
            assert "aiagentwithdhruv/skills (MIT" in pb["body"], f"{path.name} must credit its source"


def test_the_room_has_between_ten_and_thirteen_primary_agents_each_with_steps():
    reg = get_registry()
    team = reg.teams["leads"]
    assert 10 <= len(team.agents) <= 13
    for key in team.agents:
        assert len(reg.composition_of(key)) >= 2, f"{key} should be a team of steps"
