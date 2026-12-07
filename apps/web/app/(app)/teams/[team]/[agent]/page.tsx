"use client";

// One agent's own room: the primary agent at the lead desk, its sub-agents at their desks, driven live by the
// newest run that includes this agent (or ?run=). Tabs: the live room, how the harness runs it, customisation
// (rules, harness settings, prompts, versions) and its runs. The walkthrough is an ILLUSTRATION, labelled as such.
import { ArrowLeft, BookOpen, ExternalLink, Play, Square } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";
import { AgentRuns } from "@/components/agents/agent-runs";
import { ApprovalBanner } from "@/components/agents/approval-banner";
import { ChatPanel } from "@/components/brain/chat-panel";
import { CustomisePanel } from "@/components/agents/customise-panel";
import { HarnessPanel } from "@/components/agents/harness-panel";
import { StatusPill, usePermissions } from "@/components/platform/kit";
import { Character } from "@/components/room/character";
import { EventTicker } from "@/components/room/event-ticker";
import { useAgentLive, useFlight, useFreshness, useHandoff, usePrinting, useWalkthrough } from "@/components/room/hooks";
import s from "@/components/room/room.module.css";
import { RoomScene } from "@/components/room/room-scene";
import { STATE_LABEL, agentRoomDesks, isActiveRun, stepOf, type DeskView } from "@/components/room/room-state";
import type { BoardRow } from "@/components/room/whiteboard";
import { Badge, Banner, Button, Card, CardHeader, ErrorState, SkeletonRows, Tabs } from "@/components/ui";
import { useAgentDetail } from "@/lib/aentazo-api";
import type { AgentDetail, CharacterState, RoomLive } from "@/lib/aentazo-types";
import { post } from "@/lib/api";
import { ago } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import type { PipelineRun } from "@/lib/platform-types";

type Tab = "live" | "how" | "customise" | "runs";
const TAB_KEYS: Tab[] = ["live", "how", "customise", "runs"];

function switchedOffOf(detail: AgentDetail): string[] {
  const v = detail.agent?.config?.substeps_off;
  return Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : [];
}

/** Live room of one primary agent (or the labelled walkthrough when it is playing). */
function LiveRoom({ detail, teamKey, live, loaded }: { detail: AgentDetail; teamKey: string; live: RoomLive | undefined; loaded: boolean }) {
  const router = useRouter();
  const perms = usePermissions();
  const primary = detail.manifest;
  const agent = detail.agent;
  const run = live?.run ?? null;
  const step = stepOf(run, primary.key);
  const events = useMemo(() => {
    const all = live?.events ?? [];
    return step ? all.filter((e) => e.step_id === step.step_id || (e.step_id === null && e.type.startsWith("run."))) : all;
  }, [live?.events, step]);

  const { lead, desks } = agentRoomDesks(primary, detail.composition, detail.subagents, run, events, {
    installed: Boolean(agent),
    switchedOff: switchedOffOf(detail),
  });

  // ---- walkthrough (illustration only): composition order, the @self step = the lead desk
  const order = detail.composition.map((c) => (c.use === "@self" ? primary.key : c.use));
  const walk = useWalkthrough(order.length);
  const walkKey = walk.active && walk.index !== null && walk.index < order.length ? order[walk.index] : null;
  const prevKey = walk.active && walk.index !== null && walk.index > 0 && walk.index <= order.length ? order[walk.index - 1] : null;

  const isFresh = useFreshness(run?.id, events, loaded);
  const printing = usePrinting(events, isFresh);
  const liveFlight = useHandoff(events, isFresh);
  const walkFlight = useFlight(walkKey && prevKey && walk.index !== null ? { id: -(walk.index + 1), from: prevKey, to: walkKey } : null, () => true);

  const walkState = (key: string, base: DeskView): DeskView => {
    if (!walk.active || walk.index === null) return base;
    const idx = order.indexOf(key);
    let state: CharacterState = "idle";
    let bubble: string | null = null;
    if (walk.finished || idx < walk.index) {
      state = "done";
    } else if (idx === walk.index) {
      state = "working";
      bubble = base.doing || base.plain;
    }
    return { ...base, state, bubble, status: state === "done" ? "succeeded" : state === "working" ? "running" : "pending" };
  };
  const shownDesks = desks.map((d) => walkState(d.key, d));
  const shownLead: DeskView = walk.active
    ? {
        ...walkState(primary.key, lead),
        bubble:
          walkKey === primary.key
            ? lead.doing || "Putting the team's work together"
            : walk.finished
              ? "That's the whole team — run it to see it for real"
              : walkKey
                ? `${shownDesks.find((d) => d.key === walkKey)?.name ?? "A helper"} is up`
                : null,
        state: walkKey === primary.key ? "working" : walk.finished ? "done" : "idle",
      }
    : lead;

  const rows: BoardRow[] = detail.composition.map((c, i) => {
    const key = c.use === "@self" ? primary.key : c.use;
    const d = key === primary.key ? shownLead : shownDesks.find((x) => x.key === key);
    const row = (step?.substeps ?? []).find((r) => r.key === key);
    const label = c.use === "@self" ? `${primary.name} wraps up` : d?.name ?? key;
    const status = walk.active ? d?.status ?? "pending" : row?.status ?? (d?.state === "off" ? "off" : "pending");
    return { key: `${i}-${key}`, label: `${row?.path ?? `${i + 1}`} ${label}`, status };
  });

  const runIt = useAction(() => post<PipelineRun>(`/agents/${agent?.id}/run`, { input: primary.sample_input ?? undefined }), {
    success: `${primary.name} started — watch the room`,
    invalidate: [["teams"], ["room-runs"]],
    onSuccess: (r) => router.replace(`/teams/${teamKey}/${primary.key}?run=${r.id}`),
  });

  const boardTitle = walk.active
    ? "Walkthrough (illustration)"
    : run
      ? `${run.pipeline_name} · ${isActiveRun(run) ? "in progress" : run.status.replace(/_/g, " ")}`
      : "No run yet";

  return (
    <div className="space-y-3.5">
      {run && run.status === "awaiting_approval" && !walk.active ? (
        <ApprovalBanner
          runId={run.id}
          runName={run.pipeline_name}
          detail={(step?.substeps ?? []).find((r) => r.status === "awaiting_approval")?.note ?? null}
        />
      ) : null}
      <div className="flex flex-wrap items-center gap-2">
        <Button
          variant="primary"
          size="md"
          className={s.press}
          icon={<Play className="size-3.5" />}
          loading={runIt.isPending}
          disabledReason={!agent ? "Activate the room first" : agent.status !== "active" ? `This agent is ${agent.status}` : perms.reason("agents.run")}
          onClick={() => runIt.mutate(undefined)}
        >
          {primary.sample_input ? "Run with sample input" : "Run now"}
        </Button>
        {walk.active ? (
          <Button variant="secondary" size="md" className={s.press} icon={<Square className="size-3.5" />} onClick={walk.stop}>
            Stop walkthrough
          </Button>
        ) : (
          <Button variant="secondary" size="md" className={s.press} icon={<BookOpen className="size-3.5" />} onClick={walk.start} disabledReason={order.length ? null : "No steps to show"}>
            Walkthrough
          </Button>
        )}
        {run ? (
          <Link href={`/runs/${run.id}`} className="ml-auto inline-flex items-center gap-1.5 text-[12.5px] font-medium text-ink-2 hover:text-ink">
            Full run log <ExternalLink className="size-3.5" aria-hidden />
          </Link>
        ) : null}
      </div>
      {primary.sample_input && agent ? (
        <p className="-mt-2 text-[12px] text-muted">
          &ldquo;Run with sample input&rdquo; starts a real run (real tools, real model) on the example input from this agent&apos;s manifest.
        </p>
      ) : null}

      <RoomScene
        boardTitle={boardTitle}
        boardRows={rows}
        boardFooter={
          step && !walk.active
            ? `${step.items_in} in · ${step.items_out} out${step.budget ? ` · ${step.budget.used.tool_calls} tool / ${step.budget.used.model_calls} model calls` : ""}`
            : null
        }
        desks={shownDesks}
        lead={shownLead}
        waiting={!walk.active && run?.status === "awaiting_approval"}
        printing={!walk.active && printing}
        flight={walk.active ? walkFlight : liveFlight}
        banner={
          walk.active ? (
            <div className={s.walk} role="note">
              <BookOpen className="size-3.5" aria-hidden />
              <span>
                <strong>Walkthrough — an illustration, not a live run.</strong> It shows the order of the steps and what each helper does. Nothing
                is fetched, written or sent.
              </span>
            </div>
          ) : !agent ? (
            <div className={s.walk} role="note">
              This room is not activated in your workspace yet: the helpers are shown in outline.
            </div>
          ) : !run ? (
            <div className={s.walk} role="note">
              Nobody is working yet: this agent has not run. Start a run, or play the walkthrough to see what each helper does.
            </div>
          ) : null
        }
      />

      <Card>
        <CardHeader
          title="What is happening"
          subtitle={run ? `${run.pipeline_name} · started ${ago(run.started_at ?? run.created_at)}` : "Events appear here as soon as this agent runs."}
          actions={run ? <StatusPill status={run.status} /> : null}
        />
        <EventTicker events={events} empty={run ? "This run has no events for this agent yet." : "No events yet."} />
      </Card>
    </div>
  );
}

function AgentRoom() {
  const params = useParams<{ team: string; agent: string }>();
  const teamKey = params.team;
  const agentKey = params.agent;
  const search = useSearchParams();
  const runId = search.get("run");
  const initialTab = search.get("tab");
  const [tab, setTab] = useState<Tab>(TAB_KEYS.includes(initialTab as Tab) ? (initialTab as Tab) : "live");
  const detail = useAgentDetail(agentKey);
  const live = useAgentLive(teamKey, agentKey, runId);

  if (detail.isPending) return <SkeletonRows rows={8} />;
  if (detail.isError) return <ErrorState error={detail.error} onRetry={() => detail.refetch()} />;
  const d = detail.data;
  const m = d.manifest;
  const agent = d.agent;
  const run = live.data?.run ?? null;
  const step = stepOf(run, m.key);
  const headerState: CharacterState = !agent
    ? "not_installed"
    : step?.status === "running" && isActiveRun(run)
      ? "working"
      : run?.status === "awaiting_approval" && step
        ? "waiting"
        : step?.status === "failed"
          ? "failed"
          : step?.status === "succeeded"
            ? "done"
            : "idle";
  const wrongTeam = m.team !== teamKey;

  return (
    <div className="w-full max-w-none space-y-3.5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <Link href={`/teams/${teamKey}`} className="inline-flex items-center gap-1 text-[12.5px] text-muted hover:text-ink">
            <ArrowLeft className="size-3.5" aria-hidden /> {d.team && d.team.key === teamKey ? d.team.name : "Back to the room"}
          </Link>
          <div className="mt-2 flex items-center gap-3">
            <Character state={headerState} color={m.avatar.color} accessory={m.avatar.accessory} seed={m.key} size={52} label={m.name} />
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-[22px] leading-tight font-semibold text-ink">{m.name}</h1>
                <Badge>v{m.version}</Badge>
                {agent ? <Badge tone="accent">Workspace version {agent.version}</Badge> : <Badge tone="warn">Not activated</Badge>}
                <span className="text-[12px] text-muted">{STATE_LABEL[headerState]}</span>
              </div>
              <p className="mt-1 max-w-2xl text-[13.5px] text-ink-2">{m.plain_language}</p>
            </div>
          </div>
        </div>
        {agent?.last_error ? <p className="max-w-sm text-[12px] text-bad">Last error: {agent.last_error}</p> : null}
      </div>

      {wrongTeam ? (
        <Banner
          tone="info"
          title={`${m.name} belongs to the ${d.team?.name ?? m.team}`}
          action={
            <Link href={`/teams/${m.team}/${m.key}`} className="text-[12.5px] font-medium underline">
              Open it there
            </Link>
          }
        >
          It also works inside this room&apos;s workflows.
        </Banner>
      ) : null}

      <Tabs<Tab>
        tabs={[
          { value: "live", label: "Live room" },
          { value: "how", label: "How it works" },
          { value: "customise", label: "Customise" },
          { value: "runs", label: "Runs" },
        ]}
        value={tab}
        onChange={setTab}
      />

      {tab === "live" ? (
        m.kind === "primary" ? (
          <LiveRoom detail={d} teamKey={teamKey} live={live.data} loaded={!live.isPending} />
        ) : (
          <Card className="p-4 text-[13px] text-ink-2">
            {m.name} is a helper (sub-agent): it works at a desk inside the rooms of the agents that use it.
          </Card>
        )
      ) : null}
      {tab === "how" ? <HarnessPanel detail={d} /> : null}
      {tab === "customise" ? <CustomisePanel detail={d} teamKey={teamKey} /> : null}
      {tab === "runs" ? <AgentRuns agentKey={m.key} agentId={agent?.id} /> : null}
      {tab === "live" && m.kind === "primary" ? (
        <ChatPanel
          key={`agent:${m.key}`}
          scope={`agent:${m.key}`}
          title={`Ask ${m.name}`}
          suggestions={["What did you do in the last run?", `What do you need from me to do your job better?`, "Remember that our brand never says 'cheapest'"]}
        />
      ) : null}
    </div>
  );
}

export default function AgentRoomPage() {
  return (
    <Suspense fallback={<SkeletonRows rows={8} />}>
      <AgentRoom />
    </Suspense>
  );
}
