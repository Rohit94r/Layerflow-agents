"use client";

// Leads: the Lead Room's real output (the workspace's "leads" dataset). Scores come from fixed rules (same lead,
// same score); the model only writes the one-line reason. Every lead keeps the public page it came from.
import { ArrowRight, ChevronRight, ExternalLink, Target } from "lucide-react";
import Link from "next/link";
import { Fragment, useMemo, useState } from "react";
import { FilterChips, SearchInput } from "@/components/platform/kit";
import { Badge, Card, EmptyState, ErrorState, PageHeader, Skeleton, Stat, cn, td, th, type Tone } from "@/components/ui";
import { useLeads } from "@/lib/aentazo-api";
import type { LeadRow } from "@/lib/aentazo-types";
import { ago, num, titleCase } from "@/lib/format";

type Filter = "all" | "hot" | "warm" | "cold";

const CATEGORY_TONE: Record<string, Tone> = { hot: "bad", warm: "warn", cold: "info" };

function ScoreCell({ score }: { score: number | null }) {
  if (score === null || score === undefined) return <span className="text-muted">—</span>;
  const v = Math.max(0, Math.min(100, score));
  return (
    <div className="flex items-center gap-2" title={`${v} / 100`}>
      <div className="h-1.5 w-16 overflow-hidden rounded-full bg-surface-3">
        <div className={cn("h-full rounded-full", v >= 70 ? "bg-bad" : v >= 40 ? "bg-warn" : "bg-info")} style={{ width: `${v}%` }} />
      </div>
      <span className="w-7 text-right text-[12.5px] font-semibold text-ink tabular">{v}</span>
    </div>
  );
}

function hostOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

function LeadRowView({ lead, open, onToggle }: { lead: LeadRow; open: boolean; onToggle: () => void }) {
  const who = lead.name || lead.company || lead.email || lead.phone || lead.lead_id;
  return (
    <>
      <tr className="cursor-pointer" onClick={onToggle} aria-expanded={open}>
        <td className={td}>
          <div className="flex items-start gap-2">
            <ChevronRight className={cn("mt-0.5 size-3.5 shrink-0 text-muted transition-transform duration-150", open && "rotate-90")} aria-hidden />
            <div className="min-w-0">
              <p className="truncate font-medium text-ink">{who}</p>
              {lead.company && lead.name ? <p className="truncate text-[12px] text-ink-2">{lead.company}</p> : null}
              <p className="truncate text-[12px] text-muted">{[lead.email, lead.phone].filter(Boolean).join(" · ") || "no contact published"}</p>
            </div>
          </div>
        </td>
        <td className={cn(td, "text-ink-2")}>
          {lead.city ? titleCase(lead.city) : "—"}
          {lead.course ? <span className="block text-[12px] text-muted">{lead.course}</span> : null}
        </td>
        <td className={td}>
          <ScoreCell score={lead.score} />
        </td>
        <td className={td}>{lead.category ? <Badge tone={CATEGORY_TONE[lead.category] ?? "neutral"}>{lead.category}</Badge> : <span className="text-muted">—</span>}</td>
        <td className={cn(td, "text-ink-2")}>{lead.owner ?? <span className="text-muted">unassigned</span>}</td>
        <td className={cn(td, "max-w-[280px] text-[12.5px] text-ink-2")}>
          <span className="line-clamp-2">{lead.reason ?? "—"}</span>
        </td>
        <td className={td}>
          {lead.source_url ? (
            <a href={lead.source_url} target="_blank" rel="noopener noreferrer" onClick={(e) => e.stopPropagation()} className="inline-flex max-w-[180px] items-center gap-1 text-[12.5px] text-ink-2 hover:text-accent" title={lead.source_url}>
              <span className="truncate">{lead.source ? `${lead.source} · ` : ""}{hostOf(lead.source_url)}</span>
              <ExternalLink className="size-3 shrink-0" aria-hidden />
            </a>
          ) : (
            <span className="text-[12.5px] text-ink-2">{lead.source ?? "—"}</span>
          )}
          {lead.captured_at ? <span className="block text-[11.5px] text-muted">{ago(lead.captured_at)}</span> : null}
        </td>
        <td className={td}>{lead.crm_status ? <Badge tone={lead.crm_status === "sent" || lead.crm_status === "delivered" ? "ok" : lead.crm_status === "failed" ? "bad" : "neutral"}>{lead.crm_status}</Badge> : <span className="text-[12px] text-muted">not sent</span>}</td>
      </tr>
      {open ? (
        <tr>
          <td colSpan={8} className="bg-surface-2/50 px-5 py-3">
            <div className="grid gap-4 md:grid-cols-2">
              <div>
                <p className="text-[11px] font-semibold tracking-wider text-muted uppercase">Score breakdown (fixed rules)</p>
                {lead.score_breakdown?.length ? (
                  <ul className="mt-1.5 space-y-1 text-[12.5px] text-ink-2">
                    {lead.score_breakdown.map((b, i) => (
                      <li key={i} className="font-mono text-[12px]">
                        {b}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="mt-1.5 text-[12.5px] text-muted">No rule matched.</p>
                )}
              </div>
              <div className="space-y-1 text-[12.5px] text-ink-2">
                <p className="text-[11px] font-semibold tracking-wider text-muted uppercase">Details</p>
                <p>Budget: {lead.budget !== null && lead.budget !== undefined ? `₹ ${num(lead.budget)}` : "not stated"}</p>
                <p>Timeline: {lead.timeline_days !== null && lead.timeline_days !== undefined ? `${lead.timeline_days} days` : "not stated"}</p>
                <p>Status: {lead.status ?? "—"}</p>
                {lead.reason ? <p className="text-ink">Why: {lead.reason}</p> : null}
                <p className="font-mono text-[11px] text-muted">{lead.lead_id}</p>
              </div>
            </div>
          </td>
        </tr>
      ) : null}
    </>
  );
}

export default function LeadsPage() {
  const q = useLeads();
  const [filter, setFilter] = useState<Filter>("all");
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const data = q.data;
  const needle = search.trim().toLowerCase();
  const rows = useMemo(
    () =>
      (data?.items ?? [])
        .filter((l) => filter === "all" || l.category === filter)
        .filter((l) => !needle || [l.name, l.company, l.email, l.phone, l.city, l.course, l.owner].some((v) => String(v ?? "").toLowerCase().includes(needle)))
        .sort((a, b) => (b.score ?? -1) - (a.score ?? -1)),
    [data, filter, needle],
  );

  return (
    <div className="mx-auto max-w-[1280px]">
      <PageHeader
        title="Leads"
        subtitle="Scored by fixed rules (same lead, same score), routed to an owner by city. The model only writes the reason. CRM pushes and notifications wait for approval."
        actions={
          <>
            {data?.dataset_id ? (
              <Link href={`/datasets/${data.dataset_id}`} className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-line bg-surface px-2.5 text-[13px] font-medium text-ink shadow-sm hover:border-line-strong">
                Leads dataset
              </Link>
            ) : null}
            <Link href="/teams/leads" className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-accent-solid px-2.5 text-[13px] font-medium text-accent-ink shadow-sm hover:bg-accent-2">
              Lead Room <ArrowRight className="size-3.5" />
            </Link>
          </>
        }
      />
      {q.isPending ? (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            {Array.from({ length: 4 }).map((_, i) => (
              <Skeleton key={i} className="h-[92px] rounded-xl" />
            ))}
          </div>
          <Skeleton className="h-80 rounded-xl" />
        </div>
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !data?.dataset_id ? (
        <Card>
          <EmptyState
            icon={<Target />}
            title="The Lead Room is not active in this workspace"
            body="Activate the Lead Room to create the leads dataset (empty) and the Lead Desk webhook your website form can post enquiries to."
            action={
              <Link href="/teams/leads" className="text-[13px] font-medium text-accent hover:underline">
                Go to the Lead Room
              </Link>
            }
          />
        </Card>
      ) : !data.items.length ? (
        <Card>
          <EmptyState
            icon={<Target />}
            title="No leads yet"
            body="Leads appear when your website form posts to the Lead Desk webhook, or when the Lead Finder collects public business contacts from the pages you list."
            action={
              <Link href="/teams/leads" className="text-[13px] font-medium text-accent hover:underline">
                Set up the Lead Room
              </Link>
            }
          />
        </Card>
      ) : (
        <div className="space-y-6">
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            <Stat label="Leads" value={num(data.stats.total)} />
            <Stat label="Hot (70+)" value={num(data.stats.hot)} tone={data.stats.hot ? "bad" : undefined} />
            <Stat label="Warm (40–69)" value={num(data.stats.warm)} />
            <Stat label="Cold (under 40)" value={num(data.stats.cold)} />
          </div>
          <Card className="overflow-hidden">
            <div className="flex flex-wrap items-center gap-3 border-b border-line px-5 py-3">
              <FilterChips<Filter>
                value={filter}
                onChange={setFilter}
                options={[
                  { value: "all", label: "All", count: data.stats.total },
                  { value: "hot", label: "Hot", count: data.stats.hot },
                  { value: "warm", label: "Warm", count: data.stats.warm },
                  { value: "cold", label: "Cold", count: data.stats.cold },
                ]}
              />
              <SearchInput value={search} onChange={setSearch} placeholder="Search name, email, city, owner" className="ml-auto w-full sm:w-72" />
            </div>
            {rows.length ? (
              <div className="overflow-x-auto">
                <table className="data-table w-full min-w-[1080px] text-[13px]">
                  <thead>
                    <tr>
                      <th className={th}>Lead</th>
                      <th className={th}>City · interest</th>
                      <th className={th}>Score</th>
                      <th className={th}>Category</th>
                      <th className={th}>Owner</th>
                      <th className={th}>Why</th>
                      <th className={th}>Source</th>
                      <th className={th}>CRM</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((l) => (
                      <Fragment key={l.lead_id}>
                        <LeadRowView lead={l} open={open === l.lead_id} onToggle={() => setOpen((o) => (o === l.lead_id ? null : l.lead_id))} />
                      </Fragment>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <EmptyState title="No leads match these filters" />
            )}
          </Card>
        </div>
      )}
    </div>
  );
}
