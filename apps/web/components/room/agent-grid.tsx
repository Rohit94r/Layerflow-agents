"use client";

// The room's agents as a plain grid: who they are, whether they are working, and when they last ran.
import Link from "next/link";
import { StatusPill } from "@/components/platform/kit";
import { Card, CardHeader } from "@/components/ui";
import type { TeamAgentSummary } from "@/lib/aentazo-types";
import { ago } from "@/lib/format";

export function AgentGrid({ teamKey, agents }: { teamKey: string; agents: TeamAgentSummary[] }) {
  return (
    <Card>
      <CardHeader title={`${agents.length} agents in this room`} subtitle="Click an agent to see its helpers and latest work." />
      <ul className="grid gap-px bg-line sm:grid-cols-2 lg:grid-cols-3">
        {agents.map((a) => (
          <li key={a.key} className="bg-surface">
            <Link href={`/teams/${teamKey}/${a.key}`} className="flex items-center gap-3 px-4 py-3 hover:bg-surface-2">
              <span className={`size-2.5 shrink-0 rounded-full ${a.status === "running" ? "animate-pulse bg-accent" : a.status === "failed" ? "bg-bad" : a.status === "awaiting_approval" ? "bg-warn" : a.status === "succeeded" ? "bg-ok" : "bg-surface-3"}`} aria-hidden />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[13px] font-medium text-ink">{a.name}</span>
                <span className="block truncate text-[12px] text-muted">{a.last_run_at ? `last ran ${ago(a.last_run_at)}` : "not run yet"}</span>
              </span>
              {a.last_run_status ? <StatusPill status={a.last_run_status} /> : <span className="text-[11.5px] text-muted">{a.status === "not_installed" ? "off" : "idle"}</span>}
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  );
}

/** "What you get": the room's datasets as counts of what it has produced so far. */
export function WhatYouGet({ datasets }: { datasets: { slug: string; name: string; id: string | null; records: number }[] }) {
  if (!datasets.length) return null;
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      {datasets.map((d) => {
        const body = (
          <>
            <p className="text-[24px] leading-none font-semibold text-ink tabular">{d.records}</p>
            <p className="mt-1.5 text-[12.5px] text-ink-2">{d.name}</p>
          </>
        );
        return d.id ? (
          <Link key={d.slug} href={`/datasets/${d.id}`} className="rounded-xl border border-line bg-surface p-4 shadow-sm hover:border-line-strong">{body}</Link>
        ) : (
          <div key={d.slug} className="rounded-xl border border-line bg-surface p-4">{body}</div>
        );
      })}
    </div>
  );
}
