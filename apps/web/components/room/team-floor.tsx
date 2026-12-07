"use client";

// A whole team's room: one desk per primary agent (click to open its own room), the live run's steps on the board.
import type { RoomLive, TeamAgentSummary } from "@/lib/aentazo-types";
import { useFlight, useFreshness, usePrinting, type Flight } from "./hooks";
import { RoomScene } from "./room-scene";
import { isActiveRun, teamFloorDesks } from "./room-state";
import type { BoardRow } from "./whiteboard";

/** Hand-offs on the team floor happen between primary agents: one step finishing, the next one starting. */
export function stepHandoff(live: RoomLive | undefined, agents: TeamAgentSummary[]): Flight | null {
  const events = live?.events ?? [];
  if (!live?.run) return null;
  const byAgentId = new Map<string, string>();
  for (const a of agents) if (a.agent_id) byAgentId.set(a.agent_id, a.key);
  for (let i = events.length - 1; i >= 0; i -= 1) {
    const e = events[i];
    if (e.type !== "step.started" || !e.agent_id) continue;
    const to = byAgentId.get(e.agent_id);
    for (let j = i - 1; j >= 0; j -= 1) {
      const p = events[j];
      if (p.type === "step.finished" && p.agent_id) {
        const from = byAgentId.get(p.agent_id);
        return from && to && from !== to ? { id: e.id, from, to } : null;
      }
      if (p.type === "step.started") break;
    }
    return null;
  }
  return null;
}

export function TeamFloor({ teamKey, agents, live, loaded }: { teamKey: string; agents: TeamAgentSummary[]; live: RoomLive | undefined; loaded: boolean }) {
  const run = live?.run ?? null;
  const events = live?.events ?? [];
  const isFresh = useFreshness(run?.id, events, loaded);
  const desks = teamFloorDesks(agents, run, events);
  const printing = usePrinting(events, isFresh);
  const flight = useFlight(stepHandoff(live, agents), isFresh);
  const firstPending = run ? run.steps.findIndex((x) => x.status === "pending") : -1;
  const rows: BoardRow[] = run
    ? run.steps.map((st, i) => ({
        key: `${i}-${st.step_id}`,
        label: `${i + 1}. ${st.type === "approval" ? st.label ?? "Approval" : st.agent_name}`,
        status: run.status === "awaiting_approval" && i === firstPending ? "awaiting_approval" : st.status,
      }))
    : [];
  return (
    <RoomScene
      boardTitle={run ? `${run.pipeline_name} · ${isActiveRun(run) ? "in progress" : run.status.replace(/_/g, " ")}` : "No run yet — start a workflow below"}
      boardRows={rows}
      desks={desks}
      hrefFor={(key) => (agents.some((x) => x.key === key) ? `/teams/${teamKey}/${key}` : undefined)}
      waiting={run?.status === "awaiting_approval"}
      printing={printing}
      flight={flight}
    />
  );
}
