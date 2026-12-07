"use client";

// Rooms overview: every team of agents (SEO first), what it does, whether it is activated, its workflows.
import { ArrowRight, Play, Power } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { MiniFloor } from "@/components/room/room-preview";
import { StatusPill, iconFor, usePermissions } from "@/components/platform/kit";
import s from "@/components/room/room.module.css";
import { Button, PageHeader, QueryView, SkeletonRows } from "@/components/ui";
import { useActivateTeam, useTeams } from "@/lib/aentazo-api";
import type { TeamSummary, TeamWorkflowSummary } from "@/lib/aentazo-types";
import { errorMessage, post } from "@/lib/api";
import { ago } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import type { PipelineRun } from "@/lib/platform-types";
import { useToast } from "@/lib/toast";

function WorkflowRow({ teamKey, w }: { teamKey: string; w: TeamWorkflowSummary }) {
  const router = useRouter();
  const perms = usePermissions();
  const run = useAction(() => post<PipelineRun>(`/pipelines/${w.pipeline_id}/run`, {}), {
    success: `${w.name} started`,
    invalidate: [["teams"]],
    onSuccess: (r) => router.push(`/teams/${teamKey}?run=${r.id}`),
  });
  const trigger = w.trigger === "schedule" ? (w.enabled ? "Scheduled" : "Schedule paused") : w.trigger === "webhook" ? "Runs on webhook" : "Run on demand";
  return (
    <li className="flex flex-wrap items-center gap-3 py-2.5">
      <div className="min-w-0 flex-1">
        <p className="text-[13px] font-medium text-ink">{w.name}</p>
        <p className="text-[12px] text-muted">
          {trigger}
          {w.last_run ? ` · last run ${ago(w.last_run.created_at)}` : " · never run"}
        </p>
      </div>
      {w.last_run ? (
        <Link href={`/runs/${w.last_run.id}`} className="shrink-0">
          <StatusPill status={w.last_run.status} />
        </Link>
      ) : null}
      <Button
        size="sm"
        icon={<Play className="size-3.5" />}
        className={s.press}
        loading={run.isPending}
        disabledReason={!w.pipeline_id ? "Activate the room first" : perms.reason("agents.run")}
        onClick={() => run.mutate(undefined)}
      >
        Run
      </Button>
    </li>
  );
}

function TeamCard({ team }: { team: TeamSummary }) {
  const Icon = iconFor(team.icon);
  const activate = useActivateTeam(team.key);
  const toast = useToast();
  const perms = usePermissions();
  return (
    <section className="rounded-2xl border border-line bg-surface p-4 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex min-w-0 items-start gap-3">
          <span className="flex size-10 shrink-0 items-center justify-center rounded-xl text-white" style={{ background: team.color }} aria-hidden>
            <Icon className="size-5" />
          </span>
          <div className="min-w-0">
            <h2 className="text-[17px] font-semibold text-ink">{team.name}</h2>
            <p className="mt-0.5 max-w-2xl text-[13px] text-ink-2">{team.tagline}</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {team.live.running > 0 ? <span className="rounded-full bg-accent-soft px-2.5 py-1 text-[12px] font-medium text-accent">{team.live.running} running</span> : null}
          {team.live.awaiting_approval > 0 ? (
            <span className="rounded-full bg-warn-soft px-2.5 py-1 text-[12px] font-medium text-warn">{team.live.awaiting_approval} waiting for you</span>
          ) : null}
          {team.activated ? (
            <Link
              href={`/teams/${team.key}`}
              className={`${s.press} inline-flex h-9 items-center gap-1.5 rounded-lg bg-accent-solid px-3.5 text-[13px] font-medium text-accent-ink shadow-sm hover:bg-accent-2`}
            >
              Enter room <ArrowRight className="size-3.5" aria-hidden />
            </Link>
          ) : (
            <Button
              variant="primary"
              size="md"
              className={s.press}
              icon={<Power className="size-3.5" />}
              loading={activate.isPending}
              disabledReason={perms.reason("agents.manage")}
              onClick={() =>
                activate.mutate(undefined, {
                  onSuccess: (r) => toast.success(`${team.name} activated`, `${r.agents.filter((a) => a.created).length} agents and ${r.pipelines.filter((p) => p.created).length} workflows added`),
                  onError: (e) => toast.error("Could not activate", errorMessage(e)),
                })
              }
            >
              Activate room
            </Button>
          )}
        </div>
      </div>
      <div className="mt-3 grid gap-4 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <div>
          <MiniFloor team={team} size={52} />
          <p className="mt-3 text-[12.5px] leading-relaxed text-ink-2">{team.description}</p>
        </div>
        <div>
          <p className="text-[11.5px] font-semibold tracking-wide text-muted uppercase">Workflows</p>
          {team.workflows.length ? (
            <ul className="mt-1 divide-y divide-line">
              {team.workflows.map((w) => (
                <WorkflowRow key={w.key} teamKey={team.key} w={w} />
              ))}
            </ul>
          ) : (
            <p className="mt-2 text-[12.5px] text-muted">Its agents run inside other rooms&apos; workflows.</p>
          )}
          {team.workflows.some((w) => w.trigger === "schedule") ? (
            <p className="mt-2 text-[11.5px] text-muted">Schedules start paused after activation; switch them on in Workflows when the setup is complete.</p>
          ) : null}
        </div>
      </div>
    </section>
  );
}

export default function TeamsPage() {
  const teams = useTeams();
  return (
    <div className="w-full max-w-none">
      <PageHeader
        title="Rooms"
        subtitle="Each room is a team of agents. Open a room to watch them work live, open an agent to see its own small team of helpers, and change how they work."
      />
      <QueryView query={teams} skeleton={<SkeletonRows rows={6} />} isEmpty={(d) => d.length === 0} empty={<p className="text-[13px] text-muted">No rooms are registered.</p>}>
        {(items) => (
          <div className="space-y-3.5">
            {items.map((t) => (
              <TeamCard key={t.key} team={t} />
            ))}
          </div>
        )}
      </QueryView>
    </div>
  );
}
