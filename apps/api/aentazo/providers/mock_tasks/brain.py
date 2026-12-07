"""Mock model outputs for the workspace brain (tests and CI only).

    brain_chat_step   the chat agent's next action: one tool chosen from simple keywords of the message, then a reply that
                      repeats the tool result (so tests prove the loop, not the wording)
    brain_lesson      the learning loop's optional rephrase: returns the lesson unchanged
"""

from __future__ import annotations

import re
from typing import Any


def chat_step(c: dict[str, Any]) -> dict[str, Any]:
    message = str(c.get("message") or "")
    low = message.lower()
    steps = c.get("steps") or []
    tools = set(c.get("tools") or [])
    agents = [str(a) for a in c.get("agents") or []]
    if steps:
        last = steps[-1]
        prefix = "Here is what I found: " if last.get("ok") else "That did not work: "
        return {"thought": "Answer from the tool result.", "action": "reply", "args": {},
                "reply": (prefix + str(last.get("summary") or ""))[:3900]}

    def tool(name: str, args: dict[str, Any], why: str) -> dict[str, Any]:
        return {"thought": why, "action": "tool", "tool": name, "args": args}

    m = re.search(r"\bremember(?:\s+that)?\s+(.+)", message, re.I)
    if m and "memory_add" in tools:
        return tool("memory_add", {"text": m.group(1).strip()[:400], "kind": "fact"}, "The user wants this remembered.")
    for key in agents:
        if re.search(rf"\b(run|start)\b.*\b{re.escape(key)}\b", low) and "run_agent" in tools:
            return tool("run_agent", {"agent": key}, f"Start {key} as asked.")
    if ("status" in low or "progress" in low) and "run_status" in tools:
        return tool("run_status", {"limit": 5}, "Check the latest runs.")
    if "keyword" in low and "keyword_map_summary" in tools:
        return tool("keyword_map_summary", {}, "Summarise the keyword map.")
    if "lead" in low and "leads_summary" in tools:
        return tool("leads_summary", {}, "Summarise the leads.")
    if "skill" in low and "skill_list" in tools:
        return tool("skill_list", {}, "List the skills.")
    if ("agent" in low or "room" in low) and "registry_agents" in tools:
        return tool("registry_agents", {}, "List the rooms and agents.")
    return tool("memory_search", {"query": message[:300]}, "Look in the workspace memory first.")


def lesson(c: dict[str, Any]) -> dict[str, Any]:
    text = str(c.get("lesson") or "A lesson from the last run.")
    return {"lesson": text[:400] if len(text) >= 10 else (text + " (lesson)")[:400]}


TASKS = {"brain_chat_step": chat_step, "brain_lesson": lesson}
