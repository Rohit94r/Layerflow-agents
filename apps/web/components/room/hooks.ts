"use client";

// Room hooks: the live run of one agent's room, "fresh event" detection (animations play only for events that
// arrive while you watch, never for history), the hand-off paper, the printer, and the labelled walkthrough.
import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { get } from "@/lib/api";
import type { RoomEvent, RoomLive } from "@/lib/aentazo-types";
import { lastHandoff, lastPrintEvent } from "./room-state";

/** GET /teams/{team}/live?agent={key}: the newest active (else newest) run that includes this agent, or `runId`. */
export function useAgentLive(team: string, agentKey: string, runId?: string | null) {
  return useQuery({
    queryKey: ["teams", team, "live", "agent", agentKey, runId ?? "latest"],
    queryFn: () => get<RoomLive>(`/teams/${team}/live`, { agent: agentKey, run_id: runId ?? undefined }),
    refetchInterval: (q) => {
      const status = q.state.data?.run?.status;
      return status === "running" || status === "queued" ? 1_500 : 6_000;
    },
  });
}

/** Events with an id above the highest id present when data first loaded (per run) are "fresh". */
export function useFreshness(runId: string | null | undefined, events: RoomEvent[] | undefined, loaded: boolean) {
  const base = useRef<{ run: string | null; max: number } | null>(null);
  const run = runId ?? null;
  if (loaded && (base.current === null || base.current.run !== run)) {
    // A run that was just started from this page has no history: everything in it is fresh.
    const max = events && events.length ? Math.max(...events.map((e) => e.id)) : 0;
    base.current = { run, max: base.current === null ? max : 0 };
  }
  const max = base.current?.max ?? Number.POSITIVE_INFINITY;
  return (id: number) => id > max;
}

export interface Flight {
  id: number;
  from: string;
  to: string;
}

/** The paper that flies between two desks for a moment after a fresh hand-off `h`. */
export function useFlight(h: Flight | null, isFresh: (id: number) => boolean): Flight | null {
  const [flight, setFlight] = useState<Flight | null>(null);
  const hid = h && isFresh(h.id) ? h.id : null;
  const from = h?.from ?? "";
  const to = h?.to ?? "";
  useEffect(() => {
    if (hid === null) return;
    setFlight({ id: hid, from, to });
    const t = window.setTimeout(() => setFlight((f) => (f && f.id === hid ? null : f)), 1300);
    return () => window.clearTimeout(t);
  }, [hid, from, to]);
  return flight;
}

/** Hand-offs between sub-steps of one agent's room. */
export function useHandoff(events: RoomEvent[] | undefined, isFresh: (id: number) => boolean): Flight | null {
  return useFlight(events ? lastHandoff(events) : null, isFresh);
}

/** True for a moment after a fresh content save / publish / image upload. */
export function usePrinting(events: RoomEvent[] | undefined, isFresh: (id: number) => boolean): boolean {
  const [printing, setPrinting] = useState(false);
  const e = events ? lastPrintEvent(events) : null;
  const pid = e && isFresh(e.id) ? e.id : null;
  useEffect(() => {
    if (pid === null) return;
    setPrinting(true);
    const t = window.setTimeout(() => setPrinting(false), 2400);
    return () => window.clearTimeout(t);
  }, [pid]);
  return printing;
}

/**
 * Walkthrough: an ILLUSTRATION of the steps in order (clearly labelled in the UI), using the manifests' own
 * `doing` text. It never pretends to be a run and never touches the backend.
 */
export function useWalkthrough(count: number) {
  const [index, setIndex] = useState<number | null>(null);
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    setReduced(mq.matches);
  }, []);
  useEffect(() => {
    if (index === null) return;
    if (index >= count) {
      const done = window.setTimeout(() => setIndex(null), 2200);
      return () => window.clearTimeout(done);
    }
    const t = window.setTimeout(() => setIndex((i) => (i === null ? null : i + 1)), reduced ? 3600 : 2600);
    return () => window.clearTimeout(t);
  }, [index, count, reduced]);
  return {
    index,
    active: index !== null,
    finished: index !== null && index >= count,
    start: () => setIndex(0),
    stop: () => setIndex(null),
  };
}
