"use client";

// Room-wide controls for unattended work: autopilot on/off (continuous = start again N minutes after each run ends,
// or on a fixed clock), the interval, the next run of every workflow, and an emergency stop.

import { OctagonX, Repeat, Zap } from "lucide-react";
import { useState } from "react";
import { formatEvery, usePermissions } from "@/components/platform/kit";
import { Banner, Button, Card, CardHeader, Select, Toggle } from "@/components/ui";
import { useAutopilot, useStopRoom } from "@/lib/aentazo-api";
import type { TeamSummary } from "@/lib/aentazo-types";
import { errorMessage } from "@/lib/api";
import { ago } from "@/lib/format";
import { useToast } from "@/lib/toast";

const INTERVALS = [
  { v: 15, label: "15 minutes" },
  { v: 30, label: "30 minutes" },
  { v: 60, label: "1 hour" },
  { v: 180, label: "3 hours" },
  { v: 360, label: "6 hours" },
  { v: 720, label: "12 hours" },
  { v: 1440, label: "1 day" },
  { v: 10080, label: "1 week" },
];

function until(iso: string | null): string {
  if (!iso) return "—";
  const ms = new Date(iso).getTime() - Date.now();
  if (ms <= 60_000) return "any moment";
  const min = Math.round(ms / 60_000);
  return min < 120 ? `in ${min} min` : min < 2880 ? `in ${Math.round(min / 60)} h` : `in ${Math.round(min / 1440)} days`;
}

export function AutopilotPanel({ team }: { team: TeamSummary }) {
  const perms = usePermissions();
  const toast = useToast();
  const auto = useAutopilot(team.key);
  const stop = useStopRoom(team.key);
  const timed = team.workflows.filter((w) => w.trigger !== "webhook" && w.pipeline_id);
  const on = timed.some((w) => w.autopilot);
  const current = timed.find((w) => w.autopilot);
  const [mode, setMode] = useState<"continuous" | "schedule">(current?.trigger === "schedule" ? "schedule" : "continuous");
  const [every, setEvery] = useState<number>(current?.every_minutes ?? 30);

  const apply = (enabled: boolean, m = mode, e = every) =>
    auto.mutate(
      { enabled, mode: m, every_minutes: e },
      {
        onSuccess: () =>
          toast.success(
            enabled ? `Autopilot on for the ${team.name}` : "Autopilot off",
            enabled ? (m === "continuous" ? `Works around the clock: starts again ${formatEvery(e).toLowerCase()} after each run.` : `Runs ${formatEvery(e).toLowerCase()}.`) : "Workflows now run only when you start them.",
          ),
        onError: (err) => toast.error("Could not change autopilot", errorMessage(err)),
      },
    );

  if (!timed.length) return null;
  const running = team.live.running;
  return (
    <Card>
      <CardHeader
        title={
          <span className="inline-flex items-center gap-2">
            <Zap className={`size-4 ${on ? "text-accent" : "text-muted"}`} aria-hidden /> Autopilot (24/7)
          </span>
        }
        subtitle={
          team.key === "seo"
            ? on
              ? "SEO Autopilot works on its own, around the clock: an AI editor decides which blogs are posted. Nothing waits for you."
              : "Off. Switch on and SEO Autopilot audits, writes, posts and reports on its own, around the clock."
            : on
              ? "The room works on its own. Anything that changes your website still waits for your approval."
              : "Off: workflows run only when you press Run now."
        }
        actions={<Toggle checked={on} label="Autopilot" disabled={!!perms.reason("agents.manage") || auto.isPending} onChange={(v) => apply(v)} />}
      />
      <div className="space-y-3 p-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="text-[12.5px] text-ink-2">
            Mode
            <Select value={mode} onChange={(e) => { const m = e.target.value as "continuous" | "schedule"; setMode(m); if (on) apply(true, m, every); }} className="mt-1">
              <option value="continuous">Continuous: start again after each run</option>
              <option value="schedule">Fixed schedule</option>
            </Select>
          </label>
          <label className="text-[12.5px] text-ink-2">
            {mode === "continuous" ? "Rest between runs" : "Run every"}
            <Select value={every} onChange={(e) => { const v = Number(e.target.value); setEvery(v); if (on) apply(true, mode, v); }} className="mt-1">
              {INTERVALS.map((i) => (
                <option key={i.v} value={i.v}>{i.label}</option>
              ))}
            </Select>
          </label>
        </div>
        <ul className="divide-y divide-line rounded-lg border border-line">
          {timed.map((w) => (
            <li key={w.key} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-[12.5px]">
              <span className="inline-flex items-center gap-2 font-medium text-ink">
                <Repeat className={`size-3.5 ${w.autopilot ? "text-accent" : "text-muted"}`} aria-hidden />
                {w.name}
              </span>
              <span className="text-muted">
                {w.autopilot
                  ? `${w.trigger === "continuous" ? "Continuous" : formatEvery(w.every_minutes)} · next ${until(w.next_run_at)}`
                  : "Manual"}
                {w.last_run ? ` · last ran ${ago(w.last_run.created_at)}` : ""}
              </span>
            </li>
          ))}
        </ul>
        {on && team.live.awaiting_approval >= 3 ? (
          <Banner tone="warn" title="Autopilot is waiting for you">
            {team.live.awaiting_approval} runs are waiting for approval, so continuous workflows pause until you review them.
          </Banner>
        ) : null}
        <div className="flex items-center justify-between gap-3">
          <span className="text-[12px] text-muted">{running ? `${running} run(s) working now` : "Nothing running right now"}</span>
          <Button
            size="sm"
            variant="danger"
            icon={<OctagonX className="size-3.5" aria-hidden />}
            loading={stop.isPending}
            disabledReason={!running ? "Nothing is running" : perms.reason("agents.run")}
            onClick={() =>
              stop.mutate(undefined, {
                onSuccess: (r) => toast.success("Stopping", `${r.stopped} run(s) stop at the next safe point.`),
                onError: (err) => toast.error("Could not stop", errorMessage(err)),
              })
            }
          >
            Stop all runs
          </Button>
        </div>
      </div>
    </Card>
  );
}
