"use client";

// The whole room in one card: an Autorun switch, how often, what the last run did, when the next one is, and a single
// secondary "Run now". A room never shows more than two workflow cards (the first is the big Autopilot card).

import { OctagonX, Play, Zap } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { StatusPill, formatEvery, usePermissions } from "@/components/platform/kit";
import { Badge, Banner, Button, Card, Select, Toggle } from "@/components/ui";
import { useAutorun, useSetAutorun, useStopRoom } from "@/lib/aentazo-api";
import type { AutoSetupOut, AutorunIn, AutorunState, TeamDetail, TeamWorkflowSummary } from "@/lib/aentazo-types";
import { errorMessage, post } from "@/lib/api";
import { ago } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import type { PipelineRun } from "@/lib/platform-types";
import { useToast } from "@/lib/toast";

const DEFAULT_OPTIONS = [60, 360, 720, 1440, 10080];

function until(iso: string | null | undefined): string {
  if (!iso) return "not scheduled";
  const ms = new Date(iso).getTime() - Date.now();
  if (ms <= 60_000) return "any moment";
  const min = Math.round(ms / 60_000);
  return min < 120 ? `in ${min} min` : min < 2880 ? `in ${Math.round(min / 60)} h` : `in ${Math.round(min / 1440)} days`;
}

function useRunNow(teamKey: string, w: TeamWorkflowSummary | undefined) {
  const router = useRouter();
  return useAction(
    async () => {
      if (!w?.pipeline_id) throw new Error("Workflow missing: activate the room again");
      const setup = await post<AutoSetupOut>(`/teams/${teamKey}/auto-setup`, {});
      if (setup.status === "failed" || setup.status === "partial" || setup.status === "no_website") throw new Error(setup.message);
      return post<PipelineRun>(`/pipelines/${w.pipeline_id}/run`, {});
    },
    {
      success: `${w?.name ?? "Workflow"} started`,
      invalidate: [["teams"]],
      onSuccess: (r) => router.replace(`/teams/${teamKey}?run=${r.id}`),
    },
  );
}

export function AutorunCard({ team }: { team: TeamDetail }) {
  const perms = usePermissions();
  const toast = useToast();
  const w = team.workflows.find((x) => x.trigger !== "webhook" && x.pipeline_id) ?? team.workflows[0];
  const q = useAutorun(team.key);
  const set = useSetAutorun(team.key);
  const stop = useStopRoom(team.key);
  const run = useRunNow(team.key, w);
  const auto = q.data ?? (team as unknown as { autorun?: AutorunState }).autorun;
  const on = !!auto?.enabled;
  const interval = auto?.every_minutes ?? 60;
  const options = auto?.interval_options?.length ? auto.interval_options : DEFAULT_OPTIONS;
  const last = auto?.last_run ?? null;
  const running = auto?.running ?? (team.live.running ? "running" : null);
  const locked = !!perms.reason("agents.manage") || set.isPending;
  const change = (body: AutorunIn) =>
    set.mutate(body, {
      onSuccess: (r) => {
        if (body.auto_send !== undefined) toast.success(r.auto_send ? "Auto-send is on" : "Auto-send is off", r.auto_send ? "Outreach, CRM pushes and notifications go out without asking." : "Outreach waits for your approval.");
        else toast.success(r.enabled ? `${team.name} autorun is on` : "Autorun is off", r.enabled ? `Runs by itself ${formatEvery(r.every_minutes).toLowerCase()}.` : "It runs only when you press Run now.");
      },
      onError: (e) => toast.error("Could not change autorun", errorMessage(e)),
    });

  return (
    <Card className="p-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="inline-flex items-center gap-2 text-[16px] font-semibold text-ink">
            <Zap className={`size-4.5 ${on ? "text-accent" : "text-muted"}`} aria-hidden /> Autopilot
            {running ? <Badge tone="info">{running === "queued" ? "queued" : running === "awaiting_approval" ? "waiting for approval" : "working now"}</Badge> : null}
          </p>
          <p className="mt-1 max-w-xl text-[13px] text-ink-2">
            {on ? `Works on its own ${formatEvery(interval).toLowerCase()}. You do not need to press anything.` : "Off. Switch it on and this room runs by itself, around the clock."}
          </p>
        </div>
        <div className="flex items-center gap-3">
          <Toggle checked={on} label="Autorun" disabled={locked} onChange={(v) => change({ enabled: v })} />
          <span className="text-[13px] font-medium text-ink">{on ? "On" : "Off"}</span>
        </div>
      </div>
      {auto?.needs_setup ? (
        <div className="mt-3"><Banner tone="warn" title="Setup needed">{auto.needs_setup}</Banner></div>
      ) : null}
      {auto?.paused_reason ? (
        <div className="mt-3"><Banner tone="warn" title="Autorun paused">{auto.paused_reason}</Banner></div>
      ) : null}
      {auto && auto.failures > 0 && !auto.paused_reason ? (
        <p className="mt-3 text-[12.5px] text-warn">The last {auto.failures} run(s) failed in a row. It retries with a longer wait each time.</p>
      ) : null}
      <dl className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div>
          <dt className="text-[11.5px] font-semibold tracking-wider text-muted uppercase">Run every</dt>
          <dd className="mt-1">
            <Select value={interval} disabled={locked} onChange={(e) => change({ every_minutes: Number(e.target.value) })}>
              {options.includes(interval) ? null : <option value={interval}>{formatEvery(interval)}</option>}
              {options.map((v) => (
                <option key={v} value={v}>{formatEvery(v)}</option>
              ))}
            </Select>
          </dd>
        </div>
        <div>
          <dt className="text-[11.5px] font-semibold tracking-wider text-muted uppercase">Last run</dt>
          <dd className="mt-1.5 flex items-center gap-2 text-[13px] text-ink">
            {last ? (
              <>
                <StatusPill status={last.status as never} /> <span className="text-ink-2">{last.finished_at ? ago(last.finished_at) : ""}</span>
              </>
            ) : (
              <span className="text-muted">never run</span>
            )}
          </dd>
        </div>
        <div>
          <dt className="text-[11.5px] font-semibold tracking-wider text-muted uppercase">Next run</dt>
          <dd className="mt-1.5 text-[13px] text-ink">{on ? until(auto?.next_run_at) : <span className="text-muted">autorun is off</span>}</dd>
        </div>
        <div className="flex items-end gap-2 lg:justify-end">
          <Button
            size="sm"
            variant="secondary"
            icon={<Play className="size-3.5" />}
            loading={run.isPending}
            disabledReason={!w?.pipeline_id ? "Activate the room first" : perms.reason("agents.run")}
            onClick={() => run.mutate(undefined)}
          >
            {run.isPending ? "Starting..." : "Run now"}
          </Button>
          {running ? (
            <Button size="sm" variant="ghost" icon={<OctagonX className="size-3.5" />} loading={stop.isPending} disabledReason={perms.reason("agents.run")} onClick={() => stop.mutate(undefined, { onError: (e) => toast.error("Could not stop", errorMessage(e)) })}>
              Stop
            </Button>
          ) : null}
        </div>
      </dl>
      {last?.summary ? (
        <p className="mt-4 rounded-lg bg-surface-2 px-3 py-2 text-[12.5px] text-ink-2">
          Last result: {last.summary}
          {last.items_out ? ` (${last.items_out} items` + (last.content_created ? `, ${last.content_created} content` : "") + ")" : ""}
        </p>
      ) : null}
      {last?.error ? <p className="mt-2 text-[12.5px] text-bad">{last.error}</p> : null}
      {last ? (
        <Link href={`/teams/${team.key}?run=${last.run_id}`} className="mt-2 inline-block text-[12px] text-muted hover:text-ink">
          Show the last run in the room
        </Link>
      ) : null}
      {auto ? (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-3">
          <p className="max-w-xl text-[12.5px] text-ink-2">
            <span className="font-medium text-ink">Auto-send outreach.</span> Warning: when on, CRM pushes, notifications and emails are released without asking you (workspace-wide).
          </p>
          <Toggle checked={auto.auto_send} label="Auto-send outreach" disabled={locked} onChange={(v) => change({ auto_send: v })} />
        </div>
      ) : null}
    </Card>
  );
}

/** A second workflow (if the room has one), shown small. Never more than this one extra card. */
export function SecondWorkflowCard({ team }: { team: TeamDetail }) {
  const perms = usePermissions();
  const first = team.workflows.find((x) => x.trigger !== "webhook" && x.pipeline_id) ?? team.workflows[0];
  const w = team.workflows.find((x) => x !== first);
  const run = useRunNow(team.key, w);
  if (!w) return null;
  return (
    <Card className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
      <div className="min-w-0">
        <p className="text-[13px] font-semibold text-ink">{w.name}</p>
        <p className="text-[12px] text-ink-2">{w.description}</p>
        <p className="mt-0.5 text-[11.5px] text-muted">
          {w.trigger === "webhook" ? "Runs when your website sends an event" : w.is_autopilot ? "Runs on autorun" : "On demand"}
          {w.last_run ? ` · last run ${ago(w.last_run.created_at)}` : ""}
        </p>
      </div>
      {w.trigger !== "webhook" ? (
        <Button size="sm" variant="secondary" icon={<Play className="size-3.5" />} loading={run.isPending} disabledReason={perms.reason("agents.run")} onClick={() => run.mutate(undefined)}>
          Run now
        </Button>
      ) : null}
    </Card>
  );
}
