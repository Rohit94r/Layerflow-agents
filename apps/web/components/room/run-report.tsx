"use client";

// "What we did": the room's latest finished run, step by step in plain words (GET /teams/{key}/report). Each step says
// what it achieved; articles say posted or not posted and why; the written report opens below.

import { CheckCircle2, ChevronDown, ChevronRight, CircleMinus, Clock, XCircle } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Markdown, StatusPill } from "@/components/platform/kit";
import { Card, CardHeader, Skeleton } from "@/components/ui";
import { useTeamReport } from "@/lib/aentazo-api";
import { ago } from "@/lib/format";
import { postedLabel } from "./blog-posts";

function StepIcon({ status }: { status: string }) {
  if (status === "succeeded") return <CheckCircle2 className="size-4 text-ok" aria-hidden />;
  if (status === "failed") return <XCircle className="size-4 text-bad" aria-hidden />;
  if (status === "skipped") return <CircleMinus className="size-4 text-muted" aria-hidden />;
  return <Clock className="size-4 text-muted" aria-hidden />;
}

export function RunReport({ teamKey }: { teamKey: string }) {
  const q = useTeamReport(teamKey);
  const [open, setOpen] = useState(false);
  const r = q.data;
  if (q.isPending) {
    return (
      <Card className="p-4">
        <Skeleton className="h-40" />
      </Card>
    );
  }
  if (!r?.run) {
    return (
      <Card>
        <CardHeader title="What we did" subtitle="After the first run, a step-by-step report of everything the agents did appears here." />
      </Card>
    );
  }
  const posted = r.articles.filter((a) => postedLabel(a.state).posted).length;
  return (
    <Card>
      <CardHeader
        title="What we did"
        subtitle={`${r.run.name ?? "Last run"} · ${r.run.finished_at ? `finished ${ago(r.run.finished_at)}` : `started ${ago(r.run.started_at ?? "")}`}`}
        actions={<StatusPill status={r.run.status} />}
      />
      {r.articles.length ? (
        <div className="border-b border-line px-4 py-3 text-[13px]">
          <p className="font-medium text-ink">
            {posted} of {r.articles.length} blog{r.articles.length === 1 ? "" : "s"} posted on your website
          </p>
          <ul className="mt-1.5 space-y-1">
            {r.articles.map((a) => {
              const p = postedLabel(a.state);
              return (
                <li key={a.id} className="text-[12.5px]">
                  <span className={p.posted ? "text-ok" : "text-warn"}>{p.posted ? "✓ Posted" : "✗ Not posted"}</span>{" "}
                  <span className="text-ink">{a.title}</span>
                  {!p.posted && a.reason ? <span className="block pl-4 text-muted">{a.reason}</span> : null}
                </li>
              );
            })}
          </ul>
        </div>
      ) : null}
      <ol className="divide-y divide-line">
        {r.steps.map((s, i) => (
          <li key={i} className="flex items-start gap-3 px-4 py-2.5">
            <span className="mt-0.5">
              <StepIcon status={s.status} />
            </span>
            <div className="min-w-0 flex-1">
              <p className="text-[13px] font-medium text-ink">
                {i + 1}. {s.name}
                {s.status === "skipped" ? <span className="font-normal text-muted"> (skipped)</span> : null}
              </p>
              {s.error ? (
                <p className="text-[12.5px] text-bad">{s.error}</p>
              ) : s.summary ? (
                <p className="text-[12.5px] text-ink-2">{s.summary}</p>
              ) : null}
            </div>
          </li>
        ))}
      </ol>
      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line px-4 py-2.5">
        {r.report ? (
          <button type="button" onClick={() => setOpen(!open)} className="inline-flex items-center gap-1 text-[12.5px] font-medium text-ink-2 hover:text-ink">
            {open ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />} {open ? "Hide" : "Read"} the full report
          </button>
        ) : (
          <span />
        )}
        <Link href={`/runs/${r.run.id}`} className="text-[12px] text-muted hover:text-ink hover:underline">
          Technical log
        </Link>
      </div>
      {open && r.report ? (
        <div className="border-t border-line px-5 py-4">
          <Markdown text={r.report} />
        </div>
      ) : null}
    </Card>
  );
}
