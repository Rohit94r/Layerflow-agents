"use client";

// Fleet: the workspace's control tower. Every run that is queued, working or waiting for approval across all rooms,
// the workers and their lanes, the model server (models in memory, requests in flight, tokens per second), and the
// room autopilots in one place. Refreshes every 4 seconds.

import { Cpu, Gauge, OctagonX, Server, Zap } from "lucide-react";
import Link from "next/link";
import { Kpi, StatusPill, formatEvery, iconFor, usePermissions } from "@/components/platform/kit";
import { Banner, Button, Card, CardHeader, ErrorState, PageHeader, Skeleton, Toggle } from "@/components/ui";
import { useAutopilot, useFleet, useTeams } from "@/lib/aentazo-api";
import type { TeamSummary } from "@/lib/aentazo-types";
import { errorMessage, post } from "@/lib/api";
import { ago } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import { useToast } from "@/lib/toast";

function RoomRow({ team }: { team: TeamSummary }) {
  const auto = useAutopilot(team.key);
  const toast = useToast();
  const perms = usePermissions();
  const Icon = iconFor(team.icon);
  const timed = team.workflows.filter((w) => w.trigger !== "webhook" && w.pipeline_id);
  const on = timed.some((w) => w.autopilot);
  const cur = timed.find((w) => w.autopilot);
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5">
      <Link href={`/teams/${team.key}`} className="inline-flex min-w-0 items-center gap-2.5">
        <span className="flex size-7 shrink-0 items-center justify-center rounded-lg text-white" style={{ background: team.color }} aria-hidden>
          <Icon className="size-3.5" />
        </span>
        <span className="min-w-0">
          <span className="block truncate text-[13px] font-semibold text-ink">{team.name}</span>
          <span className="text-[12px] text-muted">
            {team.activated ? (on ? `Autopilot · ${cur?.trigger === "continuous" ? "continuous" : formatEvery(cur?.every_minutes).toLowerCase()}` : "Manual") : "Not activated"}
            {team.live.running ? ` · ${team.live.running} working` : ""}
            {team.live.awaiting_approval ? ` · ${team.live.awaiting_approval} waiting for you` : ""}
          </span>
        </span>
      </Link>
      <Toggle
        checked={on}
        label={`Autopilot for ${team.name}`}
        disabled={!team.activated || !timed.length || auto.isPending || !!perms.reason("agents.manage")}
        title={!team.activated ? "Activate the room first" : !timed.length ? "This room has no workflow that can run on its own" : undefined}
        onChange={(v) =>
          auto.mutate(
            { enabled: v, mode: "continuous", every_minutes: cur?.every_minutes ?? 30 },
            { onError: (e) => toast.error("Could not change autopilot", errorMessage(e)) },
          )
        }
      />
    </li>
  );
}

export default function FleetPage() {
  const q = useFleet();
  const teams = useTeams();
  const perms = usePermissions();
  const cancel = useAction((id: string) => post(`/runs/${id}/cancel`, {}), { success: "Stopping the run", invalidate: [["ops", "fleet"]] });
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const f = q.data;
  const busy = f ? f.counts.running : 0;
  const lanes = f?.capacity.model_lanes ?? 0;
  return (
    <div className="w-full max-w-none">
      <PageHeader title="Fleet" subtitle="Every agent working right now, the capacity of your server and autopilot for every room. Refreshes every few seconds." />
      {!f ? (
        <Skeleton className="h-96 rounded-xl" />
      ) : (
        <div className="space-y-4">
          {f.advice.map((a) => (
            <Banner key={a} tone="warn" title="Capacity">
              {a}
            </Banner>
          ))}
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
            <Kpi label="Working now" value={busy} hint={`${lanes} run(s) can work at once`} tone={busy ? "accent" : undefined} icon={<Gauge className="size-4" />} />
            <Kpi label="Queued" value={f.counts.queued} hint={f.counts.queued && busy >= lanes ? "Waiting for a free lane" : "Ready to start"} />
            <Kpi label="Waiting for you" value={f.counts.awaiting_approval} tone={f.counts.awaiting_approval ? "warn" : undefined} hint="Runs paused for approval" />
            <Kpi label="Model calls · 1h" value={f.model.calls_1h} hint={`${f.model.tokens_1h.toLocaleString()} tokens written`} />
            <Kpi label="Speed" value={f.model.tokens_per_s != null ? `${f.model.tokens_per_s} tok/s` : "—"} hint="Average over the last hour" icon={<Cpu className="size-4" />} />
          </div>

          <div className="grid gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
            <Card>
              <CardHeader title="Runs in flight" subtitle="Queued, working and waiting for approval, across all rooms." />
              {f.runs.length ? (
                <ul className="max-h-[520px] divide-y divide-line overflow-auto">
                  {f.runs.map((r) => (
                    <li key={r.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5">
                      <div className="min-w-0">
                        <Link href={`/runs/${r.id}`} className="text-[13px] font-semibold text-ink hover:underline">{r.name}</Link>
                        <p className="text-[12px] text-muted">
                          {r.step ? `${r.step} · ` : ""}step {Math.min(r.progress[0] + 1, r.progress[1] || 1)} of {r.progress[1] || "?"} · {r.trigger}
                          {r.started_at ? ` · started ${ago(r.started_at)}` : r.created_at ? ` · queued ${ago(r.created_at)}` : ""}
                        </p>
                        <div className="mt-1 h-1 w-48 overflow-hidden rounded-full bg-surface-3">
                          <div className="h-full bg-accent" style={{ width: `${r.progress[1] ? (100 * r.progress[0]) / r.progress[1] : 0}%` }} />
                        </div>
                      </div>
                      <div className="flex items-center gap-2">
                        <StatusPill status={r.cancel_requested ? "cancelled" : r.status} label={r.cancel_requested ? "Stopping" : undefined} />
                        <Button
                          size="xs"
                          variant="ghost"
                          icon={<OctagonX className="size-3.5" aria-hidden />}
                          disabledReason={r.cancel_requested ? "Already stopping" : perms.reason("agents.run")}
                          onClick={() => cancel.mutate(r.id)}
                        >
                          Stop
                        </Button>
                      </div>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="p-5 text-[13px] text-muted">Nothing is running. Switch on autopilot for a room to keep it working around the clock.</p>
              )}
            </Card>

            <div className="space-y-4">
              <Card>
                <CardHeader title={<span className="inline-flex items-center gap-2"><Zap className="size-4 text-accent" aria-hidden /> Rooms and autopilot</span>} subtitle="Continuous: each room starts again 30 minutes after its last run ends." />
                {teams.data ? (
                  <ul className="divide-y divide-line">
                    {teams.data.map((t) => (
                      <RoomRow key={t.key} team={t} />
                    ))}
                  </ul>
                ) : (
                  <Skeleton className="m-4 h-24" />
                )}
              </Card>
              <Card>
                <CardHeader title={<span className="inline-flex items-center gap-2"><Server className="size-4 text-muted" aria-hidden /> Server</span>} />
                <div className="space-y-3 p-4 text-[12.5px]">
                  <p className="text-ink-2">
                    Model server <span className="font-mono text-ink">{f.model.provider}</span> · writer <span className="font-mono text-ink">{f.model.writer}</span> · fast{" "}
                    <span className="font-mono text-ink">{f.model.fast}</span>
                  </p>
                  <div>
                    <p className="text-muted">Loaded in memory now</p>
                    {f.model.loaded.length ? (
                      <ul className="mt-1 space-y-0.5">
                        {f.model.loaded.map((m) => (
                          <li key={m.name} className="font-mono text-ink">{m.name} <span className="text-muted">· {m.size_mb} MB{m.vram_mb ? ` (${m.vram_mb} MB GPU)` : ""}</span></li>
                        ))}
                      </ul>
                    ) : (
                      <p className="mt-1 text-ink-2">No model loaded (it loads on the next model call).</p>
                    )}
                  </div>
                  <p className="text-ink-2">
                    Capacity: {f.capacity.model_lanes} run lane(s) · {f.capacity.agent_parallelism} parallel calls per agent · {f.capacity.model_max_inflight ?? "?"} model requests at once · {f.capacity.fetch_concurrency} page fetches at once
                  </p>
                  <div>
                    <p className="text-muted">Workers</p>
                    {f.workers.length ? (
                      <ul className="mt-1 space-y-0.5">
                        {f.workers.map((w) => (
                          <li key={w.id} className="text-ink-2">
                            <span className="font-mono text-ink">{w.id.slice(0, 24)}</span> · {w.running} job(s) · {w.model_lanes ?? "?"} run lane(s)
                            {w.model_inflight?.inflight != null ? ` · ${w.model_inflight.inflight}/${w.model_inflight.limit} model calls` : ""} · seen {w.last_seen ? ago(w.last_seen) : "—"}
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="mt-1 text-bad">No worker is alive.</p>
                    )}
                  </div>
                  <p className="text-muted">
                    More capacity: raise MODEL_CONCURRENCY, AGENT_PARALLELISM and OLLAMA_NUM_PARALLEL (keep MODEL_MAX_INFLIGHT = OLLAMA_NUM_PARALLEL) in .env and restart.
                  </p>
                </div>
              </Card>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
