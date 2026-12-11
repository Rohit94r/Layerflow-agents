"use client";

// "Agent by agent": under the animated room, every step of the run in order with what that agent actually produced,
// as soon as it finishes: its plain summary, the concrete changes (meta tags it set, code it changed, structured data,
// pictures it placed, city pages) and its written report. Real step output only (GET /teams/{key}/live → step.result).

import { CheckCircle2, ChevronDown, ChevronRight, CircleMinus, Clock, Code2, ExternalLink, FileText, Hand, Image as ImageIcon, Loader2, MapPin, Tags, XCircle } from "lucide-react";
import { useState } from "react";
import { Markdown } from "@/components/platform/kit";
import { Badge, Card, CardHeader, cn } from "@/components/ui";
import type { RoomLive, StepChange } from "@/lib/aentazo-types";

type LiveStep = NonNullable<RoomLive["run"]>["steps"][number];

function StepIcon({ status }: { status: string }) {
  if (status === "succeeded") return <CheckCircle2 className="size-4 text-ok" aria-hidden />;
  if (status === "failed") return <XCircle className="size-4 text-bad" aria-hidden />;
  if (status === "skipped") return <CircleMinus className="size-4 text-muted" aria-hidden />;
  if (status === "running") return <Loader2 className="size-4 animate-spin text-accent" aria-hidden />;
  if (status === "awaiting_approval") return <Hand className="size-4 text-info" aria-hidden />;
  return <Clock className="size-4 text-muted" aria-hidden />;
}

/** Unified diff with added / removed lines coloured. */
function Diff({ text }: { text: string }) {
  return (
    <pre className="max-h-72 overflow-auto rounded-lg border border-line bg-surface-2 p-2.5 font-mono text-[11.5px] leading-relaxed">
      {text.split("\n").map((ln, i) => (
        <div
          key={i}
          className={cn(
            ln.startsWith("+") && !ln.startsWith("+++") && "bg-emerald-500/10 text-emerald-700",
            ln.startsWith("-") && !ln.startsWith("---") && "bg-red-500/10 text-red-700",
            ln.startsWith("@@") && "text-info",
          )}
        >
          {ln || " "}
        </div>
      ))}
    </pre>
  );
}

const CITY_TONE = { live: "ok", needs_fixes: "warn", planned: "accent", opportunity: "neutral" } as const;
const CITY_LABEL = { live: "Live", needs_fixes: "Needs fixes", planned: "New page ready", opportunity: "Suggested" } as const;

function Change({ c }: { c: StepChange }) {
  const [open, setOpen] = useState(false);
  if (c.kind === "meta") {
    return (
      <div className="rounded-lg border border-line p-3">
        <p className="flex items-center gap-1.5 text-[12.5px] font-medium text-ink">
          <Tags className="size-3.5 text-muted" aria-hidden /> Meta tags set for “{c.title}”
        </p>
        <dl className="mt-2 grid gap-1.5 text-[12.5px] sm:grid-cols-[140px_minmax(0,1fr)]">
          {c.fields.map((f) => (
            <div key={f.name} className="contents">
              <dt className="text-muted">{f.name}</dt>
              <dd className="font-mono text-[12px] break-words text-ink">{f.value}</dd>
            </div>
          ))}
        </dl>
        {c.issues.length ? <p className="mt-2 text-[12px] text-warn">Still to fix: {c.issues.join("; ")}</p> : null}
      </div>
    );
  }
  if (c.kind === "code") {
    return (
      <div className="rounded-lg border border-line p-3">
        <div className="flex flex-wrap items-center gap-2">
          <p className="flex items-center gap-1.5 text-[12.5px] font-medium text-ink">
            <Code2 className="size-3.5 text-muted" aria-hidden /> Code change{c.files.length ? `: ${c.files.join(", ")}` : ""}
          </p>
          {c.status ? <Badge tone={c.status === "applied" ? "ok" : c.status === "rejected" ? "bad" : "info"}>{c.status.replace(/_/g, " ")}</Badge> : null}
          {c.pr_url ? (
            <a href={c.pr_url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-[12px] text-accent hover:underline">
              Pull request <ExternalLink className="size-3" />
            </a>
          ) : null}
        </div>
        {c.reason ? <p className="mt-1 text-[12px] text-muted">{c.reason}</p> : null}
        <div className="mt-2">{c.diff ? <Diff text={c.diff} /> : c.snippet ? <Diff text={c.snippet} /> : null}</div>
      </div>
    );
  }
  if (c.kind === "schema") {
    return (
      <div className="rounded-lg border border-line p-3">
        <button type="button" onClick={() => setOpen(!open)} className="flex w-full items-center gap-1.5 text-left text-[12.5px] font-medium text-ink">
          {open ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}
          Structured data for “{c.title}”: {c.types.join(", ")}
        </button>
        {c.issues.length ? <p className="mt-1 text-[12px] text-warn">Removed as invalid: {c.issues.join("; ")}</p> : null}
        {open ? <pre className="mt-2 max-h-72 overflow-auto rounded-lg bg-surface-2 p-2.5 font-mono text-[11.5px]">{JSON.stringify(c.json, null, 2)}</pre> : null}
      </div>
    );
  }
  if (c.kind === "images") {
    return (
      <div className="rounded-lg border border-line p-3">
        <p className="flex items-center gap-1.5 text-[12.5px] font-medium text-ink">
          <ImageIcon className="size-3.5 text-muted" aria-hidden /> Pictures for “{c.title}”
        </p>
        <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-3">
          {c.images.map((im, i) => (
            <figure key={i} className="overflow-hidden rounded-lg border border-line">
              {im.url && /^(https?:|\/)/.test(im.url) ? (
                // eslint-disable-next-line @next/next/no-img-element -- stored workspace media of any host
                <img src={im.url} alt={im.alt ?? ""} loading="lazy" className="aspect-[1.9] w-full object-cover" />
              ) : (
                <div className="flex aspect-[1.9] items-center justify-center bg-surface-2 text-[11.5px] text-muted">not stored (test run)</div>
              )}
              <figcaption className="space-y-0.5 p-2 text-[11.5px]">
                {im.match ? <Badge tone={im.match === "your own photo" ? "ok" : im.match === "branded picture" ? "accent" : "info"}>{im.match}</Badge> : null}
                <p className="line-clamp-2 text-ink-2">{im.alt}</p>
                {im.credit ? <p className="truncate text-muted">{im.credit}{im.license ? ` · ${im.license}` : ""}</p> : null}
              </figcaption>
            </figure>
          ))}
        </div>
        {c.empty.length ? <p className="mt-2 text-[12px] text-muted">Left empty: {c.empty.join("; ")}</p> : null}
      </div>
    );
  }
  if (c.kind === "city_page") {
    return (
      <div className="flex items-start gap-2.5 rounded-lg border border-line p-2.5">
        <MapPin className="mt-0.5 size-3.5 shrink-0 text-muted" aria-hidden />
        <div className="min-w-0 flex-1 text-[12.5px]">
          <div className="flex flex-wrap items-center gap-2">
            <a href={c.url} target="_blank" rel="noopener noreferrer" className="truncate font-medium text-ink hover:underline">{c.url}</a>
            <Badge tone={CITY_TONE[c.status]}>{CITY_LABEL[c.status]}</Badge>
            {c.score !== null ? <span className="text-muted tabular">{c.score}/100</span> : null}
          </div>
          {c.fixes.length ? <p className="mt-0.5 text-ink-2">Fix: {c.fixes[0]}</p> : null}
          {c.plan ? <p className="mt-0.5 text-ink-2">Title: {c.plan.title}</p> : null}
          {c.plan?.missing.length ? <p className="mt-0.5 text-muted">Needs: {c.plan.missing.join("; ")}</p> : null}
        </div>
      </div>
    );
  }
  return (
    <div className="rounded-lg border border-line p-3">
      <p className="flex items-center gap-1.5 text-[12.5px] font-medium text-ink">
        <FileText className="size-3.5 text-muted" aria-hidden /> Article written: “{c.title}” ({c.words} words)
      </p>
      <p className="mt-1 line-clamp-3 text-[12px] text-ink-2">{c.excerpt.replace(/[#*!\[\]]/g, "")}</p>
    </div>
  );
}

function Step({ step, n, latest }: { step: LiveStep; n: number; latest: string | null }) {
  const r = step.result;
  const hasDetail = !!(r && (r.changes.length || r.report));
  const [open, setOpen] = useState(false);
  const [report, setReport] = useState(false);
  const name = step.label || step.agent_name;
  const status: string = step.status;
  return (
    <li className="px-4 py-3">
      <div className="flex items-start gap-3">
        <span className="mt-0.5">
          <StepIcon status={status} />
        </span>
        <div className="min-w-0 flex-1">
          <button
            type="button"
            disabled={!hasDetail}
            onClick={() => setOpen(!open)}
            className={cn("flex w-full items-center gap-1.5 text-left text-[13px] font-medium text-ink", hasDetail && "hover:text-accent")}
          >
            <span className="tabular text-muted">{n}.</span> {name}
            {step.label && step.label !== step.agent_name ? <span className="font-normal text-muted">· {step.agent_name}</span> : null}
            {hasDetail ? (open ? <ChevronDown className="ml-auto size-3.5 text-muted" /> : <ChevronRight className="ml-auto size-3.5 text-muted" />) : null}
          </button>
          {status === "running" ? (
            <p className="text-[12.5px] text-accent">{latest ?? "Working…"}</p>
          ) : step.error ? (
            <p className="text-[12.5px] text-bad">{step.error}</p>
          ) : r?.summary ? (
            <p className="text-[12.5px] text-ink-2">{r.summary}</p>
          ) : status === "skipped" ? (
            <p className="text-[12.5px] text-muted">Skipped</p>
          ) : status === "pending" || status === "queued" ? (
            <p className="text-[12.5px] text-muted">Waiting for the agents before it</p>
          ) : null}
          {r && r.changes.length && !open ? (
            <p className="mt-0.5 text-[11.5px] text-muted">
              {r.changes.length} result{r.changes.length === 1 ? "" : "s"} · click to see exactly what changed
            </p>
          ) : null}
          {open && r ? (
            <div className="mt-2.5 space-y-2">
              {r.changes.map((c, i) => (
                <Change key={i} c={c} />
              ))}
              {r.report ? (
                <div>
                  <button type="button" onClick={() => setReport(!report)} className="inline-flex items-center gap-1 text-[12.5px] font-medium text-ink-2 hover:text-ink">
                    {report ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />} {report ? "Hide" : "Read"} this agent&apos;s report
                  </button>
                  {report ? (
                    <div className="mt-2 rounded-lg border border-line px-4 py-3">
                      <Markdown text={r.report} />
                    </div>
                  ) : null}
                </div>
              ) : null}
            </div>
          ) : null}
        </div>
      </div>
    </li>
  );
}

export function StepFeed({ live }: { live: RoomLive | undefined }) {
  const run = live?.run;
  if (!run) {
    return (
      <Card>
        <CardHeader title="Agent by agent" subtitle="When a workflow runs, each agent's output appears here as soon as it finishes." />
      </Card>
    );
  }
  const lastMsg = (agentName: string) => {
    const e = [...(live?.events ?? [])].reverse().find((x) => x.agent_name === agentName);
    return e ? e.message.replace(/^\[[^\]]+\]\s*/, "") : null;
  };
  const done = run.steps.filter((s) => s.status === "succeeded" || s.status === "skipped").length;
  return (
    <Card>
      <CardHeader title="Agent by agent" subtitle={`${run.pipeline_name}: ${done} of ${run.steps.length} step${run.steps.length === 1 ? "" : "s"} done. Click a step to see exactly what it changed.`} />
      <ol className="divide-y divide-line">
        {run.steps.map((st, i) => (
          <Step key={st.step_id ?? i} step={st} n={i + 1} latest={st.status === "running" ? lastMsg(st.agent_name) : null} />
        ))}
      </ol>
    </Card>
  );
}
