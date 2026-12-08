"use client";

// What the room added to or changed on the client's website, newest first: every article (draft → approval →
// published → verified) and every external effect (code patch, search-engine ping, delivery). When something did NOT
// reach the website, the row says exactly why. Real rows only (GET /teams/{key}/changes).

import { CheckCircle2, CircleAlert, CircleDashed, Clock, ExternalLink, FileText, GitPullRequest, Hand, Radio, Send, XCircle } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";
import { FilterChips } from "@/components/platform/kit";
import { Badge, Card, CardHeader } from "@/components/ui";
import { useTeamChanges } from "@/lib/aentazo-api";
import type { ChangeState, SiteChange } from "@/lib/aentazo-types";
import { ago } from "@/lib/format";

type Tone = "ok" | "warn" | "bad" | "neutral" | "info" | "accent";

export const STATE_META: Record<ChangeState, { label: string; tone: Tone; group: Group }> = {
  verified: { label: "Live · verified", tone: "ok", group: "live" },
  published: { label: "Live", tone: "ok", group: "live" },
  done: { label: "Done", tone: "ok", group: "live" },
  live_mismatch: { label: "Live · differs", tone: "warn", group: "problem" },
  awaiting_approval: { label: "Needs your approval", tone: "info", group: "waiting" },
  approved: { label: "Approved", tone: "accent", group: "waiting" },
  manual: { label: "Post manually", tone: "info", group: "waiting" },
  draft: { label: "Draft", tone: "neutral", group: "waiting" },
  held: { label: "Held by quality gate", tone: "warn", group: "problem" },
  failed: { label: "Failed", tone: "bad", group: "problem" },
  rejected: { label: "Rejected", tone: "neutral", group: "problem" },
};

type Group = "all" | "live" | "waiting" | "problem";

const PUBLISHING_ROOMS = new Set(["seo", "content"]);

const KIND_ICON = { article: FileText, code_patch: GitPullRequest, indexnow: Radio, publish: Send, notify: Send, crm_push: Send } as const;

function StateIcon({ state }: { state: ChangeState }) {
  const g = STATE_META[state]?.group;
  if (state === "failed") return <XCircle className="size-4 text-bad" aria-hidden />;
  if (state === "awaiting_approval") return <Hand className="size-4 text-info" aria-hidden />;
  if (g === "live") return <CheckCircle2 className="size-4 text-ok" aria-hidden />;
  if (g === "problem") return <CircleAlert className="size-4 text-warn" aria-hidden />;
  if (state === "draft") return <CircleDashed className="size-4 text-muted" aria-hidden />;
  return <Clock className="size-4 text-muted" aria-hidden />;
}

function Row({ c }: { c: SiteChange }) {
  const [open, setOpen] = useState(false);
  const meta = STATE_META[c.state] ?? { label: c.state, tone: "neutral" as Tone };
  const Icon = KIND_ICON[c.kind] ?? FileText;
  const d = c.detail ?? {};
  return (
    <li className="px-4 py-3">
      <div className="flex items-start gap-3">
        <span className="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-lg border border-line bg-surface-2 text-ink-2">
          <Icon className="size-3.5" aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" onClick={() => setOpen(!open)} className="text-left text-[13.5px] font-semibold text-ink hover:underline">
              {c.title}
            </button>
            <Badge tone={meta.tone}>
              <StateIcon state={c.state} />
              {meta.label}
            </Badge>
            {c.at ? <span className="text-[12px] text-muted">{ago(c.at)}</span> : null}
          </div>
          {c.reason ? <p className={`mt-0.5 text-[12.5px] ${meta.tone === "bad" ? "text-bad" : meta.tone === "warn" ? "text-warn" : "text-ink-2"}`}>{c.reason}</p> : null}
          <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px] text-muted">
            {c.url ? (
              <a href={c.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-medium text-accent hover:underline">
                {c.url.replace(/^https?:\/\//, "").slice(0, 70)} <ExternalLink className="size-3" aria-hidden />
              </a>
            ) : null}
            {c.kind === "article" && typeof d.words === "number" ? <span>{d.words} words · {d.images ?? 0} image(s){d.quality != null ? ` · quality ${d.quality}` : ""}</span> : null}
            {c.content_id ? <Link href={`/content/${c.content_id}`} className="hover:text-ink hover:underline">Open article</Link> : null}
            {c.run_id ? <Link href={`/runs/${c.run_id}`} className="hover:text-ink hover:underline">Run log</Link> : null}
            {c.by ? <span>by {c.by}</span> : null}
          </div>
          {open ? (
            <div className="mt-2 space-y-1.5 rounded-lg border border-line bg-surface-2 p-3 text-[12.5px]">
              {d.title_tag ? <p><span className="text-muted">Title tag:</span> <span className="text-ink-2">{String(d.title_tag)}</span></p> : null}
              {d.meta_description ? <p><span className="text-muted">Meta description:</span> <span className="text-ink-2">{String(d.meta_description)}</span></p> : null}
              {d.slug ? <p><span className="text-muted">Slug:</span> <span className="font-mono text-ink-2">{String(d.slug)}</span></p> : null}
              {d.destinations?.length ? (
                <div>
                  <p className="text-muted">Destinations:</p>
                  <ul className="mt-1 space-y-0.5">
                    {d.destinations.map((x, i) => (
                      <li key={i} className="text-ink-2">
                        {x.name ?? "connection"} — <span className={x.status === "failed" ? "text-bad" : ""}>{x.status}</span>
                        {x.url ? <> · <a className="underline" href={x.url} target="_blank" rel="noreferrer">{x.url}</a></> : null}
                        {x.error ? <span className="text-bad"> · {x.error}</span> : null}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : c.kind === "article" ? <p className="text-muted">Not sent to any destination yet.</p> : null}
              {c.kind !== "article"
                ? Object.entries(d).filter(([, v]) => v !== null && v !== undefined && v !== "").map(([k, v]) => (
                    <p key={k}><span className="text-muted">{k.replace(/_/g, " ")}:</span> <span className="text-ink-2">{Array.isArray(v) ? v.join(", ") : String(v)}</span></p>
                  ))
                : null}
            </div>
          ) : null}
        </div>
      </div>
    </li>
  );
}

export function SiteChanges({ teamKey }: { teamKey: string }) {
  const q = useTeamChanges(teamKey);
  const [group, setGroup] = useState<Group>("all");
  const items = useMemo(() => q.data?.items ?? [], [q.data]);
  const count = (g: Group) => (g === "all" ? items.length : items.filter((c) => STATE_META[c.state]?.group === g).length);
  const shown = group === "all" ? items : items.filter((c) => STATE_META[c.state]?.group === group);
  // Rooms that never touch the website (scraper, images…) only show this card once they actually did something.
  if (!PUBLISHING_ROOMS.has(teamKey) && !items.length) return null;
  return (
    <Card>
      <CardHeader
        title="What changed on your website"
        subtitle="Every page this room added or changed, where it is now, and why anything did not go live."
      />
      <div className="border-b border-line px-4 pb-3">
        <FilterChips
          value={group}
          onChange={setGroup}
          options={[
            { value: "all", label: "All", count: count("all") },
            { value: "live", label: "Live on the site", count: count("live") },
            { value: "waiting", label: "Waiting", count: count("waiting") },
            { value: "problem", label: "Not live (why)", count: count("problem") },
          ]}
        />
      </div>
      {q.isPending ? (
        <p className="p-5 text-[13px] text-muted">Loading…</p>
      ) : shown.length ? (
        <ul className="max-h-[560px] divide-y divide-line overflow-auto">
          {shown.map((c) => (
            <Row key={c.id} c={c} />
          ))}
        </ul>
      ) : (
        <p className="p-5 text-[13px] text-muted">
          {items.length ? "Nothing in this group." : "Nothing has been added to the website yet. Run a workflow (or switch on autopilot) and every new page shows up here."}
        </p>
      )}
    </Card>
  );
}
