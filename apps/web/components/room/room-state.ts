// Pure mapping from REAL run state (run steps + nested sub-step rows + execution events) to what the room shows:
// one character state and one plain-language bubble per desk. Nothing here invents activity: no run → idle room.
import type {
  CharacterState,
  HarnessRunStepExtras,
  Manifest,
  RoomEvent,
  RoomLive,
  StepSpec,
  SubStepRow,
  TeamAgentSummary,
} from "@/lib/aentazo-types";
import type { RunStep } from "@/lib/platform-types";

export type LiveRun = NonNullable<RoomLive["run"]>;
export type LiveStep = RunStep & HarnessRunStepExtras;

/** Friendly names of every tool in the registry (platform tools + harness tools). */
export const TOOL_LABEL: Record<string, string> = {
  "web.fetch": "Read a web page",
  "web.search": "Search the news",
  "rss.read": "Read a news feed",
  "sitemap.read": "Read a sitemap",
  "html.extract": "Pull out the main text",
  "ai.extract": "Pick out named fields",
  "seo.analyze": "Check on-page SEO",
  "dataset.read": "Look up your data",
  "dataset.upsert": "Save to your dataset",
  "dataset.query": "Query your data",
  "content.save": "Save a draft",
  "content.list": "Check published content",
  "publish.connection": "Publish to your website",
  "http.request": "Send to your CRM / API",
  "notify.send": "Notify your team",
  "image.discover": "Find a page's lead image",
  "links.collect": "Collect links",
  "doc.read": "Read a PDF",
  "image.search": "Search open-licence images",
  "image.hash": "Check an image",
  "suggest.keywords": "Check search suggestions",
  "model.generate": "Write with the model",
  "image.upload": "Store an image",
  "repo.read": "Read your site's code",
  "repo.patch": "Prepare a code change",
  "indexnow.submit": "Tell search engines",
  "gsc.import": "Read Search Console data",
  "runs.pending": "Gather what waits for you",
};

/** Present-tense verbs for the bubbles while a tool runs. */
const TOOL_VERB: Record<string, string> = {
  "web.fetch": "Reading a web page",
  "web.search": "Searching the news",
  "rss.read": "Reading a news feed",
  "sitemap.read": "Reading the sitemap",
  "html.extract": "Pulling out the main text",
  "ai.extract": "Picking out the fields you asked for",
  "seo.analyze": "Checking on-page SEO",
  "dataset.read": "Looking up your data",
  "dataset.upsert": "Saving to your dataset",
  "dataset.query": "Querying your data",
  "content.save": "Saving the draft",
  "content.list": "Checking what you already published",
  "publish.connection": "Publishing to your website",
  "http.request": "Sending to your CRM",
  "notify.send": "Notifying your team",
  "image.discover": "Looking for the page's image",
  "links.collect": "Collecting links",
  "doc.read": "Reading a PDF",
  "image.search": "Searching open-licence images",
  "image.hash": "Checking the image",
  "suggest.keywords": "Checking search suggestions",
  "model.generate": "Writing with the model",
  "image.upload": "Storing the image",
  "repo.read": "Reading your site's code",
  "repo.patch": "Preparing a code change",
  "indexnow.submit": "Telling search engines",
  "gsc.import": "Reading Search Console data",
  "runs.pending": "Gathering what waits for you",
};

export function toolLabel(key: string): string {
  return TOOL_LABEL[key] ?? key;
}

export function toolVerb(key: string): string {
  return TOOL_VERB[key] ?? `Using ${key}`;
}

const MAX_BUBBLE = 70;

export function clip(text: string | null | undefined, max = MAX_BUBBLE): string {
  const t = (text ?? "").replace(/\s+/g, " ").trim();
  return t.length > max ? `${t.slice(0, max - 1).trimEnd()}…` : t;
}

function hostOf(value: unknown): string | null {
  if (typeof value !== "string" || !/^https?:\/\//i.test(value)) return null;
  try {
    return new URL(value).hostname.replace(/^www\./, "");
  } catch {
    return null;
  }
}

function str(v: unknown): string | null {
  return typeof v === "string" && v.trim() ? v.trim() : null;
}

function num(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

/** "[2.1 keyword_expand] message" → "message" (harness log prefix). */
export function stripPrefix(message: string): string {
  return message.replace(/^\[\d+(?:\.\d+)?\s+[a-z0-9_]+\]\s*/i, "");
}

export type Tone = "info" | "ok" | "warn" | "bad" | "muted";

export interface PlainEvent {
  id: number;
  at: string;
  who: string; // "Keyword & Locale Engine › Keyword Expander"
  text: string; // plain-language sentence
  tone: Tone;
  substep: string | null;
  subagent: string | null;
}

/** One execution event → one sentence a non-technical client understands. Null = not worth showing. */
export function describeEvent(e: RoomEvent): PlainEvent | null {
  const d = e.data ?? {};
  const sub = str(d.subagent_name);
  const who = [e.agent_name, sub].filter(Boolean).join(" › ") || "Aentazo";
  const base = { id: e.id, at: e.at, who, substep: str(d.substep), subagent: str(d.subagent) };
  const tool = str(d.tool);
  switch (e.type) {
    case "run.queued":
      return { ...base, text: "Queued — waiting for a free worker", tone: "muted" };
    case "run.started":
      return { ...base, text: d.resumed ? "Picked the work back up" : "Started", tone: "info" };
    case "run.finished":
      return { ...base, text: clip(stripPrefix(e.message), 120) || "Finished", tone: "ok" };
    case "run.failed":
      return { ...base, text: clip(stripPrefix(e.message), 120) || "The run failed", tone: "bad" };
    case "run.cancelled":
      return { ...base, text: clip(e.message, 120) || "Cancelled", tone: "muted" };
    case "run.awaiting_approval":
    case "approval.requested":
      return { ...base, text: clip(stripPrefix(e.message), 120) || "Waiting for your approval", tone: "warn" };
    case "run.retrying":
    case "substep.retrying":
      return { ...base, text: "Hit a temporary problem — trying again", tone: "warn" };
    case "step.started":
      return { ...base, text: `Started with ${num(d.items) ?? 0} item(s)`, tone: "info" };
    case "step.finished":
      return { ...base, text: `Done — handed ${num(d.items_out) ?? 0} item(s) on`, tone: "ok" };
    case "step.failed":
      return { ...base, text: `Stopped: ${clip(str(d.error) ?? stripPrefix(e.message), 100)}`, tone: "bad" };
    case "step.skipped":
      return { ...base, text: clip(stripPrefix(e.message), 120) || "Skipped", tone: "muted" };
    case "substep.started":
      return { ...base, text: str(d.doing) ?? (clip(stripPrefix(e.message), 120) || "Started"), tone: "info" };
    case "substep.finished":
      return { ...base, text: `Passed ${num(d.items_out) ?? 0} item(s) on`, tone: "ok" };
    case "substep.failed":
      return { ...base, text: `Hit a problem: ${clip(str(d.error) ?? stripPrefix(e.message), 90)}`, tone: "bad" };
    case "substep.skipped":
      return { ...base, text: "Switched off for this workspace", tone: "muted" };
    case "tool.called": {
      const args = (d.args ?? {}) as Record<string, unknown>;
      const where = hostOf(args.url) ?? str(args.query);
      return { ...base, text: tool ? `${toolVerb(tool)}${where ? ` · ${clip(where, 40)}` : ""}` : clip(e.message, 100), tone: "info" };
    }
    case "tool.result":
      if (d.ok === false) return { ...base, text: `${tool ? toolLabel(tool) : "A tool"} didn't work — moving on`, tone: "warn" };
      return null;
    case "tool.denied":
      return { ...base, text: `Not allowed: ${tool ? toolLabel(tool) : "that tool"}`, tone: "bad" };
    case "model.called":
      if (d.fallback) return { ...base, text: "The writer model is busy — using the fast model", tone: "warn" };
      return { ...base, text: `Thinking with ${str(d.model) ?? "the model"}`, tone: "info" };
    case "budget.exceeded":
      return { ...base, text: "Out of budget — stopped before spending more", tone: "bad" };
    case "budget.items_capped":
      return { ...base, text: clip(stripPrefix(e.message), 120), tone: "warn" };
    case "contract.violation":
      return { ...base, text: "Output didn't match its contract — flagged for review", tone: "warn" };
    case "step.log": {
      const msg = clip(stripPrefix(e.message), 120);
      if (!msg) return null;
      return { ...base, text: msg, tone: e.level === "error" ? "bad" : e.level === "warn" ? "warn" : "muted" };
    }
    default:
      return e.message ? { ...base, text: clip(stripPrefix(e.message), 120), tone: e.level === "error" ? "bad" : e.level === "warn" ? "warn" : "muted" } : null;
  }
}

/* ------------------------------------------------------------------ desks */

export interface DeskView {
  key: string; // sub-agent key, or the primary key for the lead
  name: string;
  doing: string;
  plain: string;
  color: string;
  accessory: Manifest["avatar"]["accessory"];
  state: CharacterState;
  bubble: string | null;
  path: string | null; // "2.1"
  status: string; // raw row status (for the whiteboard)
  optional: boolean;
  isLead: boolean;
  note: string | null;
  tools: number;
  modelCalls: number;
  durationMs: number | null;
}

const ACTIVE_RUN = new Set(["queued", "running", "awaiting_approval"]);

export function isActiveRun(run: LiveRun | null | undefined): boolean {
  return Boolean(run && ACTIVE_RUN.has(run.status));
}

/** The run step that executed primary agent `key` (kind === key), if this run has one. */
export function stepOf(run: LiveRun | null | undefined, key: string): LiveStep | null {
  if (!run) return null;
  const steps = run.steps as LiveStep[];
  return steps.find((s) => String(s.kind) === key) ?? null;
}

/** Latest event (newest first scan) matching `pred`. */
export function lastEvent(events: RoomEvent[], pred: (e: RoomEvent) => boolean): RoomEvent | null {
  for (let i = events.length - 1; i >= 0; i -= 1) if (pred(events[i])) return events[i];
  return null;
}

/** Fine state while something runs: the latest tool/model event of that desk decides. */
function activityState(latest: RoomEvent | null): { state: CharacterState; bubble: string | null } {
  if (!latest) return { state: "working", bubble: null };
  const d = latest.data ?? {};
  if (latest.type === "tool.called") {
    const tool = str(d.tool);
    const plain = describeEvent(latest);
    return { state: "tool", bubble: plain?.text ?? (tool ? toolVerb(tool) : null) };
  }
  if (latest.type === "model.called") return { state: "thinking", bubble: describeEvent(latest)?.text ?? "Thinking" };
  if (latest.type === "approval.requested" || latest.type === "run.awaiting_approval") return { state: "waiting", bubble: "Waiting for your approval" };
  if (latest.type === "budget.exceeded") return { state: "failed", bubble: "Out of budget" };
  if (latest.type === "tool.denied") return { state: "failed", bubble: describeEvent(latest)?.text ?? "Not allowed" };
  const plain = describeEvent(latest);
  return { state: "working", bubble: plain?.text ?? null };
}

function rowState(row: SubStepRow, events: RoomEvent[], runStatus: string | undefined): { state: CharacterState; bubble: string | null } {
  switch (row.status) {
    case "off":
      return { state: "off", bubble: "Switched off" };
    case "skipped":
      return { state: "off", bubble: row.note ? clip(row.note) : "Skipped" };
    case "succeeded":
      return { state: "done", bubble: row.note ? clip(row.note) : `Passed ${row.items_out} item(s) on` };
    case "failed":
      return { state: "failed", bubble: clip(row.error ?? row.note ?? "Hit a problem") };
    case "awaiting_approval":
      return { state: "waiting", bubble: clip(row.note ?? "Waiting for your approval") };
    case "running": {
      if (runStatus && !ACTIVE_RUN.has(runStatus)) return { state: "idle", bubble: null };
      const latest = lastEvent(events, (e) => e.data?.subagent === row.key && ["tool.called", "model.called", "substep.started", "approval.requested", "budget.exceeded", "tool.denied", "step.log"].includes(e.type));
      const act = activityState(latest);
      return { state: act.state, bubble: act.bubble ?? clip(row.doing) };
    }
    default:
      return { state: "idle", bubble: null };
  }
}

/**
 * Desks of ONE primary agent's room: the lead (the primary agent itself) + one desk per composition step.
 * `run` = the run to show (may be null: then everyone is idle and bubbles are empty — nothing is invented).
 */
export function agentRoomDesks(
  primary: Manifest,
  composition: StepSpec[],
  subagents: Record<string, Manifest>,
  run: LiveRun | null,
  events: RoomEvent[],
  opts: { installed: boolean; switchedOff?: string[] } = { installed: true },
): { lead: DeskView; desks: DeskView[]; step: LiveStep | null } {
  const step = stepOf(run, primary.key);
  const rows = step?.substeps ?? [];
  const off = new Set(opts.switchedOff ?? []);
  const desks: DeskView[] = composition.map((s, i) => {
    const isSelf = s.use === "@self";
    const m = isSelf ? primary : subagents[s.use];
    const key = isSelf ? primary.key : s.use;
    const row = rows.find((r) => r.key === key) ?? rows[i] ?? null;
    const base: DeskView = {
      key,
      name: s.label ?? (isSelf ? `${primary.name} (lead)` : m?.name ?? s.use),
      doing: m?.doing ?? "",
      plain: m?.plain_language ?? "",
      color: m?.avatar.color ?? primary.avatar.color,
      accessory: m?.avatar.accessory ?? "none",
      state: opts.installed ? "idle" : "not_installed",
      bubble: null,
      path: row?.path ?? null,
      status: row?.status ?? (off.has(key) || !s.enabled ? "off" : "pending"),
      optional: !s.locked && !isSelf,
      isLead: isSelf,
      note: row?.note ?? null,
      tools: row?.tool_calls ?? 0,
      modelCalls: row?.model_calls ?? 0,
      durationMs: row?.duration_ms ?? null,
    };
    if (!opts.installed) return base;
    if (row && step) {
      const st = rowState(row, events, run?.status);
      return { ...base, ...st };
    }
    if (off.has(key) || (!s.enabled && !s.locked && !isSelf)) return { ...base, state: "off", bubble: null };
    return base;
  });

  // The lead: coordinates while the step runs; mirrors the step's outcome afterwards.
  const selfDesk = desks.find((d) => d.isLead) ?? null;
  let leadState: CharacterState = opts.installed ? "idle" : "not_installed";
  let leadBubble: string | null = null;
  if (step && opts.installed) {
    const anyWaiting = desks.some((d) => d.state === "waiting");
    if (run?.status === "awaiting_approval" && (anyWaiting || step.status === "pending")) {
      leadState = "waiting";
      leadBubble = "I need your approval to continue";
    } else if (step.status === "running" && isActiveRun(run)) {
      if (selfDesk && (selfDesk.state === "working" || selfDesk.state === "tool" || selfDesk.state === "thinking")) {
        leadState = selfDesk.state;
        leadBubble = selfDesk.bubble;
      } else {
        const current = desks.find((d) => d.state === "working" || d.state === "tool" || d.state === "thinking");
        leadState = "working";
        leadBubble = current ? `Watching ${current.name} work` : "Coordinating the team";
      }
    } else if (step.status === "succeeded") {
      leadState = "done";
      leadBubble = `Finished · ${step.items_out} item(s) out`;
    } else if (step.status === "failed") {
      leadState = "failed";
      leadBubble = clip(step.error ?? "Stopped");
    }
  }
  const lead: DeskView = {
    key: primary.key,
    name: primary.name,
    doing: primary.doing,
    plain: primary.plain_language,
    color: primary.avatar.color,
    accessory: primary.avatar.accessory,
    state: leadState,
    bubble: leadBubble,
    path: step ? String((run?.steps ?? []).indexOf(step as RunStep) + 1) : null,
    status: step?.status ?? "pending",
    optional: false,
    isLead: true,
    note: null,
    tools: step?.tool_calls ?? 0,
    modelCalls: step?.model_calls ?? 0,
    durationMs: step?.duration_ms ?? null,
  };
  // The lead desk shows the primary; the @self row stays on the board but not as a second character.
  return { lead, desks: desks.filter((d) => !d.isLead), step };
}

/** Desks of a whole team room: one per primary agent, state from the live run first, else the agent summary. */
export function teamFloorDesks(agents: TeamAgentSummary[], run: LiveRun | null, events: RoomEvent[]): DeskView[] {
  return agents.map((a) => {
    const base: DeskView = {
      key: a.key,
      name: a.name,
      doing: a.doing,
      plain: a.plain_language,
      color: a.avatar.color,
      accessory: a.avatar.accessory,
      state: "idle",
      bubble: null,
      path: null,
      status: a.status,
      optional: false,
      isLead: false,
      note: null,
      tools: 0,
      modelCalls: 0,
      durationMs: null,
    };
    if (!a.agent_id || a.status === "not_installed") return { ...base, state: "not_installed" };
    const step = stepOf(run, a.key);
    if (step && run) {
      const idx = (run.steps ?? []).indexOf(step as RunStep);
      const path = idx >= 0 ? String(idx + 1) : null;
      if (step.status === "running" && isActiveRun(run)) {
        const latest = lastEvent(events, (e) => e.agent_id === a.agent_id && ["tool.called", "model.called", "substep.started", "approval.requested", "step.started"].includes(e.type));
        const act = activityState(latest);
        const runningRow = (step.substeps ?? []).find((r) => r.status === "running");
        return { ...base, path, status: step.status, state: act.state, bubble: act.bubble ?? (runningRow ? clip(`${runningRow.name}: ${runningRow.doing}`) : clip(a.doing)) };
      }
      if (run.status === "awaiting_approval" && (step.substeps ?? []).some((r) => r.status === "awaiting_approval")) {
        return { ...base, path, status: "awaiting_approval", state: "waiting", bubble: "Waiting for your approval" };
      }
      if (step.status === "succeeded") return { ...base, path, status: step.status, state: "done", bubble: `Done · ${step.items_out} item(s) out` };
      if (step.status === "failed") return { ...base, path, status: step.status, state: "failed", bubble: clip(step.error ?? "Stopped") };
      if (step.status === "skipped") return { ...base, path, status: step.status, state: "off", bubble: "Skipped this run" };
      if (step.status === "pending" && isActiveRun(run)) return { ...base, path, status: step.status, state: "idle", bubble: "Waiting for my turn" };
      return { ...base, path, status: step.status };
    }
    switch (a.status) {
      case "running":
        return { ...base, state: "working", bubble: clip(a.doing) };
      case "awaiting_approval":
        return { ...base, state: "waiting", bubble: "Waiting for your approval" };
      case "failed":
        return { ...base, state: "failed", bubble: "Last run stopped — open me to see why" };
      default:
        return base;
    }
  });
}

/** The most recent hand-off: a sub-step that finished, and the next desk that started after it. */
export function lastHandoff(events: RoomEvent[]): { id: number; from: string; to: string } | null {
  for (let i = events.length - 1; i >= 0; i -= 1) {
    const e = events[i];
    if (e.type !== "substep.started") continue;
    const to = str(e.data?.subagent);
    if (!to) continue;
    for (let j = i - 1; j >= 0; j -= 1) {
      const p = events[j];
      if (p.type === "substep.finished" && p.step_id === e.step_id) {
        const from = str(p.data?.subagent);
        return from && from !== to ? { id: e.id, from, to } : null;
      }
      if (p.type === "substep.started" && p.step_id === e.step_id) break;
    }
    return null;
  }
  return null;
}

/** A content save / publish happened (the printer prints). */
export function lastPrintEvent(events: RoomEvent[]): RoomEvent | null {
  return lastEvent(events, (e) => e.type === "tool.result" && e.data?.ok !== false && ["content.save", "publish.connection", "image.upload"].includes(String(e.data?.tool ?? "")));
}

export const STATE_LABEL: Record<CharacterState, string> = {
  idle: "Idle",
  working: "Working",
  thinking: "Thinking",
  tool: "Using a tool",
  waiting: "Needs you",
  done: "Done",
  failed: "Stopped",
  off: "Switched off",
  not_installed: "Not activated",
};
