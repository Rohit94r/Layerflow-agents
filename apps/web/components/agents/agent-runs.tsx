"use client";

// Runs that involved one agent: its own runs and every workflow run with a step of its kind.
import { useQuery } from "@tanstack/react-query";
import { ChevronRight } from "lucide-react";
import Link from "next/link";
import { StatusPill } from "@/components/platform/kit";
import { Card, EmptyState, SkeletonRows } from "@/components/ui";
import { get } from "@/lib/api";
import type { HarnessRunStepExtras } from "@/lib/aentazo-types";
import { ago, ms } from "@/lib/format";
import type { PipelineRun } from "@/lib/platform-types";

export function useAgentRuns(agentKey: string, agentId: string | null | undefined) {
  return useQuery({
    queryKey: ["room-runs", agentKey, agentId ?? "none"],
    queryFn: async () => {
      const all = (await get<{ items: PipelineRun[] }>("/runs", { limit: 100 })).items;
      return all.filter((r) => (agentId && r.agent_id === agentId) || r.steps.some((s) => String(s.kind) === agentKey));
    },
    refetchInterval: 6_000,
  });
}

export function AgentRuns({ agentKey, agentId }: { agentKey: string; agentId: string | null | undefined }) {
  const q = useAgentRuns(agentKey, agentId);
  if (q.isPending) return <SkeletonRows rows={5} />;
  const runs = q.data ?? [];
  if (!runs.length) {
    return (
      <Card>
        <EmptyState title="No runs yet" body="Runs of this agent — on its own or inside a workflow — appear here with every step and sub-step." />
      </Card>
    );
  }
  return (
    <Card>
      <ul className="divide-y divide-line">
        {runs.map((r) => {
          const step = r.steps.find((s) => String(s.kind) === agentKey) as (PipelineRun["steps"][number] & HarnessRunStepExtras) | undefined;
          const subs = step?.substeps ?? [];
          const done = subs.filter((x) => x.status === "succeeded").length;
          const active = subs.filter((x) => x.status !== "off").length;
          return (
            <li key={r.id}>
              <Link href={`/runs/${r.id}`} className="flex items-center gap-3 px-4 py-3 transition-colors hover:bg-surface-2">
                <div className="min-w-0 flex-1">
                  <p className="truncate text-[13px] font-medium text-ink">{r.pipeline_name}</p>
                  <p className="mt-0.5 text-[12px] text-muted">
                    {ago(r.created_at)} · {r.trigger}
                    {r.duration_ms !== null ? ` · ${ms(r.duration_ms)}` : ""}
                    {active ? ` · ${done}/${active} steps done` : ""}
                    {r.content_created ? ` · ${r.content_created} content` : ""}
                  </p>
                  {r.error ? <p className="mt-0.5 truncate text-[12px] text-bad">{r.error}</p> : null}
                </div>
                <StatusPill status={r.status} />
                <ChevronRight className="size-4 shrink-0 text-muted" aria-hidden />
              </Link>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}
