"use client";

import { useMemo } from "react";
import { useTeams } from "@/lib/aentazo-api";

export interface ScopeOption {
  value: string; // "workspace" | "room:<key>" | "agent:<key>"
  label: string;
  group: "Workspace" | "Rooms" | "Agents";
}

export interface AgentOption {
  key: string;
  name: string;
  room: string;
}

/** Memory / chat scopes from the workspace's real rooms and their agents. */
export function useScopeOptions() {
  const teams = useTeams();
  return useMemo(() => {
    const options: ScopeOption[] = [{ value: "workspace", label: "Whole workspace", group: "Workspace" }];
    const agents: AgentOption[] = [];
    const names: Record<string, string> = { workspace: "Whole workspace" };
    for (const t of teams.data ?? []) {
      options.push({ value: `room:${t.key}`, label: t.name, group: "Rooms" });
      names[`room:${t.key}`] = t.name;
      for (const a of t.agents) {
        if (!agents.some((x) => x.key === a.key)) agents.push({ key: a.key, name: a.name, room: t.name });
      }
    }
    for (const a of agents) {
      options.push({ value: `agent:${a.key}`, label: a.name, group: "Agents" });
      names[`agent:${a.key}`] = a.name;
    }
    return { options, agents, names, loading: teams.isPending };
  }, [teams.data, teams.isPending]);
}
