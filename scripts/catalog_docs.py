"""Regenerate docs/product/agents.md from config/catalog/agents.json (the catalogue is the source of truth).

    python scripts/catalog_docs.py
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATEGORIES = {
    "seo": "SEO", "content": "Write & create", "images": "Images", "research": "Research", "sales": "Sales & leads",
    "collect": "Collect data", "data": "Clean & save data", "publishing": "Publish", "operations": "Operations & alerts",
    "assist": "Assistants", "support": "Customer support",
}
ROOMS = {"seo": "SEO Room", "leads": "Lead Room"}


def anchor(name: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", name.lower())).strip("-")


def main() -> None:
    data = json.loads((ROOT / "config" / "catalog" / "agents.json").read_text(encoding="utf-8"))
    agents = data["agents"]
    groups: dict[str, list[dict]] = {}
    for a in agents:
        groups.setdefault(a["category"], []).append(a)
    order = [c for c in CATEGORIES if c in groups] + [c for c in groups if c not in CATEGORIES]
    out = [
        "# Agent guide", "",
        f"Every agent in the LayerFlow catalogue ({len(agents)} agents, catalogue v{data['version']}), in plain language.",
        "Activate one from **Agents → Catalogue**, fill in the highlighted fields, press **Test**, then use it alone or in a "
        "workflow. Agents marked *SEO Room* or *Lead Room* are installed automatically with that room "
        "([SEO Room](../rooms/seo-room.md), [Lead Room](../rooms/lead-room.md)).", "",
        "> Generated from `config/catalog/agents.json` by `scripts/catalog_docs.py`. Edit the JSON, not this file.", "",
        "| Category | Agents |", "| --- | --- |",
    ]
    for c in order:
        out.append(f"| {CATEGORIES.get(c, c.title())} | " + " · ".join(f"[{a['name']}](#{anchor(a['name'])})" for a in groups[c]) + " |")
    for c in order:
        out += ["", f"## {CATEGORIES.get(c, c.title())}"]
        for a in groups[c]:
            tier = a.get("pricing", {}).get("tier", "free").title()
            room = f" · {ROOMS[a['room']]}" if a.get("room") in ROOMS else ""
            out += ["", f'<a id="{anchor(a["name"])}"></a>', f"### {a['name']}", "", f"**{a['everyday_use']}** ({tier}{room})", "",
                    a["description"], ""]
            if a.get("capabilities"):
                out.append(f"- **Can do:** {', '.join(a['capabilities'])}")
            if a.get("required_config"):
                out.append(f"- **You fill in:** {', '.join(f'`{k}`' for k in a['required_config'])}")
            if a.get("integrations"):
                out.append(f"- **Needs a connection:** {', '.join(a['integrations'])}")
            if a.get("example_workflows"):
                out.append(f"- **Try:** {' | '.join(a['example_workflows'])}")
            out.append(f"- Engine: `{a['kind']}`")
    (ROOT / "docs" / "product" / "agents.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"wrote docs/product/agents.md ({len(agents)} agents)")


if __name__ == "__main__":
    main()
