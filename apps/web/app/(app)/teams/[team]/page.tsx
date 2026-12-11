"use client";

// One room: the team's agents at their desks, driven live by the latest (or chosen) run, its workflows, the
// approval banner and a plain-language ticker of what is happening.
import { ArrowLeft, ArrowRight, Database, ExternalLink, Play, Power } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { ApprovalBanner } from "@/components/agents/approval-banner";
import { ChatPanel } from "@/components/brain/chat-panel";
import { CopyField, StatusPill, formatEvery, iconFor, usePermissions } from "@/components/platform/kit";
import { Character } from "@/components/room/character";
import { EventTicker } from "@/components/room/event-ticker";
import s from "@/components/room/room.module.css";
import { AutopilotPanel } from "@/components/room/autopilot";
import { QuickSettings } from "@/components/room/quick-settings";
import { BlogPosts } from "@/components/room/blog-posts";
import { ResearchIntake } from "@/components/room/research-intake";
import { RoomResults } from "@/components/room/results";
import { RunReport } from "@/components/room/run-report";
import { FixPromptCard } from "@/components/room/fix-prompt";
import { RunNotifier } from "@/components/room/run-notifier";
import { SiteChanges } from "@/components/room/site-changes";
import { StepFeed } from "@/components/room/step-feed";
import { TeamFloor } from "@/components/room/team-floor";
import { Banner, Button, Card, CardHeader, ErrorState, SkeletonRows } from "@/components/ui";
import { useActivateTeam, useRoomLive, useTeam } from "@/lib/aentazo-api";
import type { AutoSetupOut, RoomLive, TeamDetail, TeamWorkflowSummary } from "@/lib/aentazo-types";
import { errorMessage, post } from "@/lib/api";
import { ago } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import type { PipelineRun } from "@/lib/platform-types";
import { useToast } from "@/lib/toast";

function waitingDetail(live: RoomLive | undefined): string | null {
  const run = live?.run;
  if (!run) return null;
  for (const st of run.steps) {
    const row = (st.substeps ?? []).find((r) => r.status === "awaiting_approval");
    if (row) return `${st.agent_name} › ${row.name}: ${row.note ?? "waiting for approval"}`;
  }
  const last = [...(run.steps ?? [])].reverse().flatMap((st) => st.logs ?? []).find((l) => /approv/i.test(l.message));
  return last?.message ?? null;
}

function WorkflowCard({ teamKey, w }: { teamKey: string; w: TeamWorkflowSummary }) {
  const router = useRouter();
  const perms = usePermissions();
  // Set the room up from the connected website first (a no-op once it is configured), then start the run.
  const run = useAction(async () => {
    const setup = await post<AutoSetupOut>(`/teams/${teamKey}/auto-setup`, {});
    if (setup.status === "failed" || setup.status === "partial" || setup.status === "no_website") {
      throw new Error(setup.message);
    }
    return post<PipelineRun>(`/pipelines/${w.pipeline_id}/run`, {});
  }, {
    success: `${w.name} started — watch the room`,
    invalidate: [["teams"]],
    onSuccess: (r) => router.replace(`/teams/${teamKey}?run=${r.id}`),
  });
  const trigger =
    w.trigger === "continuous"
      ? `Autopilot: continuous, ${formatEvery(w.every_minutes).toLowerCase()} rest${w.enabled ? "" : " (paused)"}`
      : w.trigger === "schedule"
        ? `${formatEvery(w.every_minutes)}${w.enabled ? "" : " (paused)"}`
        : w.trigger === "webhook"
          ? "Runs when your website sends an event"
          : "Run on demand";
  return (
    <div className="rounded-xl border border-line p-3.5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <p className="text-[13.5px] font-semibold text-ink">{w.name}</p>
          <p className="mt-0.5 text-[12.5px] text-ink-2">{w.description}</p>
          <p className="mt-1 text-[12px] text-muted">
            {trigger}
            {w.last_run ? ` · last run ${ago(w.last_run.created_at)}` : " · never run"}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {w.last_run ? (
            <Link href={`/teams/${teamKey}?run=${w.last_run.id}`} title="Show this run in the room">
              <StatusPill status={w.last_run.status} />
            </Link>
          ) : null}
          <Button
            size="sm"
            variant="primary"
            className={s.press}
            icon={<Play className="size-3.5" />}
            loading={run.isPending}
            disabledReason={!w.pipeline_id ? "Workflow missing — activate the room again" : perms.reason("agents.run")}
            onClick={() => run.mutate(undefined)}
          >
            {run.isPending ? "Reading your website…" : "Run now"}
          </Button>
        </div>
      </div>
      {w.webhook_url ? (
        <div className="mt-3">
          <CopyField value={w.webhook_url} label="Webhook" />
        </div>
      ) : null}
    </div>
  );
}

function NotActivated({ team }: { team: TeamDetail }) {
  const activate = useActivateTeam(team.key);
  const toast = useToast();
  const perms = usePermissions();
  return (
    <div className="space-y-3.5">
      <Card className="p-4">
        <p className="max-w-3xl text-[13.5px] leading-relaxed text-ink-2">{team.description}</p>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <Button
            variant="primary"
            size="md"
            className={s.press}
            icon={<Power className="size-3.5" />}
            loading={activate.isPending}
            disabledReason={perms.reason("agents.manage")}
            onClick={() =>
              activate.mutate(undefined, {
                onSuccess: (r) =>
                  toast.success(`${team.name} activated`, `${r.agents.filter((a) => a.created).length} agents, ${r.datasets.filter((d) => d.created).length} datasets and ${r.pipelines.filter((p) => p.created).length} workflows added`),
                onError: (e) => toast.error("Could not activate", errorMessage(e)),
              })
            }
          >
            Activate this room
          </Button>
          <span className="text-[12.5px] text-muted">Creates the agents, empty datasets and workflows in this workspace. Nothing runs until you start it.</span>
        </div>
      </Card>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {team.agents.map((a) => (
          <Link key={a.key} href={`/teams/${team.key}/${a.key}`} className={`${s.press} flex items-start gap-3 rounded-xl border border-line bg-surface p-3.5 shadow-sm hover:border-line-strong`}>
            <Character state="not_installed" color={a.avatar.color} accessory={a.avatar.accessory} seed={a.key} size={46} label={a.name} />
            <div className="min-w-0">
              <p className="text-[13.5px] font-semibold text-ink">{a.name}</p>
              <p className="mt-0.5 text-[12.5px] text-ink-2">{a.plain_language}</p>
            </div>
          </Link>
        ))}
      </div>
      {team.datasets.length ? (
        <Card>
          <CardHeader title="Datasets this room creates" subtitle="They start empty: the agents fill them from real work." />
          <ul className="divide-y divide-line">
            {team.datasets.map((d) => (
              <li key={d.slug} className="flex items-center gap-2 px-4 py-2.5 text-[13px]">
                <Database className="size-3.5 text-muted" aria-hidden />
                <span className="text-ink">{d.name}</span>
                <span className="font-mono text-[11.5px] text-muted">{d.slug}</span>
              </li>
            ))}
          </ul>
        </Card>
      ) : null}
    </div>
  );
}

/** Errors that mean "this room has nothing to work on yet", not "something broke": the fix is onboarding. */
const NEEDS_SETUP = /no keywords to plan|add seed|no (cities|courses|topics|sites?|urls?)|nothing to (plan|crawl|audit)|site_url|website (is )?(not set|required)/i;

function RunProblem({ run, teamKey }: { run: NonNullable<RoomLive["run"]>; teamKey: string }) {
  const toast = useToast();
  const auto = useAction(() => post<AutoSetupOut>(`/teams/${teamKey}/auto-setup?force=true`, {}), {
    invalidate: [["teams"], ["agents"]],
    onSuccess: (r) => (r.status === "configured" ? toast.success("Room set up", r.message) : toast.error("Setup incomplete", r.message)),
  });
  if (run.status !== "failed" || !run.error) return null;
  const setup = NEEDS_SETUP.test(run.error);
  return (
    <Banner
      tone={setup ? "warn" : "bad"}
      title={setup ? "This room needs its setup before it can work" : "The last run stopped"}
      action={
        setup ? (
          <Button size="sm" variant="primary" loading={auto.isPending} onClick={() => auto.mutate(undefined)}>
            Set up from my website
          </Button>
        ) : (
          <Link href={`/runs/${run.id}`}>
            <Button size="sm" variant="secondary">Open the run log</Button>
          </Link>
        )
      }
    >
      <p>{run.error}</p>
      {setup ? (
        <p className="mt-1">
          This reads the website you connected and works out what your business is. A city-based business gets its cities
          and courses filled in; any other site (a product, shop or blog) has the city features switched off and gets blogs
          about what it offers. Then run the workflow again. You can review everything under{" "}
          <Link href="/onboarding" className="underline">Onboard a website</Link>.
        </p>
      ) : null}
    </Banner>
  );
}

function TeamRoom() {
  const params = useParams<{ team: string }>();
  const teamKey = params.team;
  const search = useSearchParams();
  const runId = search.get("run");
  const detail = useTeam(teamKey);
  const live = useRoomLive(teamKey, runId);

  if (detail.isPending) return <SkeletonRows rows={8} />;
  if (detail.isError) return <ErrorState error={detail.error} onRetry={() => detail.refetch()} />;
  const team = detail.data;
  const Icon = iconFor(team.icon);
  const run = live.data?.run ?? null;

  return (
    <div className="w-full max-w-none space-y-3.5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <Link href="/teams" className="inline-flex items-center gap-1 text-[12.5px] text-muted hover:text-ink">
            <ArrowLeft className="size-3.5" aria-hidden /> All rooms
          </Link>
          <div className="mt-1.5 flex items-center gap-2.5">
            <span className="flex size-9 shrink-0 items-center justify-center rounded-xl text-white" style={{ background: team.color }} aria-hidden>
              <Icon className="size-4.5" />
            </span>
            <h1 className="text-[22px] leading-tight font-semibold text-ink">{team.name}</h1>
          </div>
          <p className="mt-1 max-w-2xl text-[13.5px] text-ink-2">{team.tagline}</p>
        </div>
        <div className="flex items-center gap-3">
          {team.activated ? <RunNotifier live={live.data} roomName={team.name} /> : null}
          {run ? (
            <Link href={`/runs/${run.id}`} className="inline-flex items-center gap-1.5 text-[12.5px] font-medium text-ink-2 hover:text-ink">
              Full run log <ExternalLink className="size-3.5" aria-hidden />
            </Link>
          ) : null}
        </div>
      </div>

      {!team.activated ? (
        <NotActivated team={team} />
      ) : (
        <>
          {run ? <RunProblem teamKey={teamKey} run={run} /> : null}
          {run && run.status === "awaiting_approval" ? <ApprovalBanner runId={run.id} runName={run.pipeline_name} detail={waitingDetail(live.data)} /> : null}
          {runId && run && run.id === runId ? (
            <p className="text-[12px] text-muted">
              Showing the run started {ago(run.created_at)}.{" "}
              <Link href={`/teams/${teamKey}`} className="font-medium text-ink-2 underline">
                Follow the latest run instead
              </Link>
            </p>
          ) : null}
          {team.key === "scraper" ? <ResearchIntake teamKey={team.key} /> : null}
          <TeamFloor teamKey={team.key} agents={team.agents} live={live.data} loaded={!live.isPending} />
          <p className="text-[12px] text-muted">
            Click an agent to open its own room and watch its helpers. {run ? null : "The room is quiet: nothing has run yet."}
          </p>
          <StepFeed live={live.data} />
          <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            <Card>
              <CardHeader title="Workflows" subtitle="Start a workflow and watch the agents pass the work along." />
              <div className="space-y-3 p-4">
                {team.workflows.length ? (
                  team.workflows.map((w) => <WorkflowCard key={w.key} teamKey={team.key} w={w} />)
                ) : (
                  <p className="text-[12.5px] text-muted">This room&apos;s agents are used inside other rooms&apos; workflows.</p>
                )}
              </div>
            </Card>
            <div className="space-y-4">
              <AutopilotPanel team={team} />
              <QuickSettings teamKey={team.key} firstAgent={team.agents[0]?.key} />
            </div>
          </div>
          {team.key === "seo" || team.key === "content" ? <BlogPosts teamKey={team.key} /> : null}
          <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            <RunReport teamKey={team.key} />
            <Card>
              <CardHeader
                title="What is happening"
                subtitle={run ? `${run.pipeline_name} · started ${ago(run.started_at ?? run.created_at)}` : "Live events appear here as soon as a run starts."}
                actions={run ? <StatusPill status={run.status} /> : null}
              />
              <EventTicker events={live.data?.events ?? []} empty="No events yet." />
            </Card>
          </div>
          <SiteChanges teamKey={team.key} />
          {team.key === "seo" ? <FixPromptCard teamKey={team.key} /> : null}
          <RoomResults teamKey={team.key} />
          <ChatPanel
            key={`room:${team.key}`}
            scope={`room:${team.key}`}
            title={`Ask the ${team.name}`}
            suggestions={[
              "What did you do in the last run?",
              ...(team.workflows[0] ? [`Run the ${team.workflows[0].name}`] : []),
              "Remember that our brand never says 'cheapest'",
            ]}
          />
          {team.datasets.length ? (
            <Card>
              <CardHeader title="Data this room keeps" />
              <ul className="grid gap-px bg-line sm:grid-cols-2 lg:grid-cols-4">
                {team.datasets.map((d) => (
                  <li key={d.slug} className="bg-surface px-4 py-3">
                    {d.id ? (
                      <Link href={`/datasets/${d.id}`} className="group flex items-center justify-between gap-2">
                        <span className="min-w-0">
                          <span className="block truncate text-[13px] font-medium text-ink">{d.name}</span>
                          <span className="text-[12px] text-muted">{d.records} record(s)</span>
                        </span>
                        <ArrowRight className="size-3.5 text-muted group-hover:text-ink" aria-hidden />
                      </Link>
                    ) : (
                      <span className="text-[13px] text-muted">{d.name} (not created)</span>
                    )}
                  </li>
                ))}
              </ul>
            </Card>
          ) : null}
        </>
      )}
    </div>
  );
}

export default function TeamRoomPage() {
  return (
    <Suspense fallback={<SkeletonRows rows={8} />}>
      <TeamRoom />
    </Suspense>
  );
}
