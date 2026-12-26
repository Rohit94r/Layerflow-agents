"use client";

// Leads: a simple, table-first list of what the Lead Room found. Scores come from fixed rules; click a row to see
// the evidence and how the score was built. The room fills this page by itself (Autopilot).
import { ArrowRight, ExternalLink, Target } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";
import { FilterChips, SearchInput } from "@/components/platform/kit";
import { Badge, Card, Drawer, EmptyState, ErrorState, PageHeader, Skeleton, Stat, cn, td, th, type Tone } from "@/components/ui";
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
      <div className="h-1.5 w-14 overflow-hidden rounded-full bg-surface-3">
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

function EmailStatus({ lead }: { lead: LeadRow }) {
  if (!lead.email) return <span className="text-[12.5px] text-muted">no email</span>;
  const st = lead.email_status;
  if (!st) return <span className="text-[12.5px] text-ink-2">{lead.email}</span>;
  const ok = st === "valid_mx" || st === "valid";
  return (
    <div className="min-w-0">
      <p className="truncate text-[12.5px] text-ink-2">{lead.email}</p>
      <Badge tone={ok ? "ok" : "warn"}>{ok ? "verified" : titleCase(st.replace(/_/g, " "))}</Badge>
    </div>
  );
}

function LeadDrawer({ lead, onClose }: { lead: LeadRow | null; onClose: () => void }) {
  const who = lead ? lead.name || lead.company || lead.email || lead.phone || lead.lead_id : "";
  return (
    <Drawer open={!!lead} onClose={onClose} title={who}>
      {lead ? (
        <div className="space-y-5 text-[13px] text-ink-2">
          <div className="flex items-center gap-3">
            <ScoreCell score={lead.score} />
            {lead.category ? <Badge tone={CATEGORY_TONE[lead.category] ?? "neutral"}>{lead.category}</Badge> : null}
            <span className="text-muted">Owner: {lead.owner ?? "unassigned"}</span>
          </div>
          <section>
            <p className="text-[11px] font-semibold tracking-wider text-muted uppercase">Contact</p>
            <p className="mt-1">{lead.company ?? "—"}</p>
            <p>{[lead.email, lead.phone].filter(Boolean).join(" · ") || "no contact published"}</p>
            <p>{[lead.city && titleCase(lead.city), lead.course].filter(Boolean).join(" · ")}</p>
          </section>
          <section>
            <p className="text-[11px] font-semibold tracking-wider text-muted uppercase">Evidence</p>
            {lead.evidence ? <p className="mt-1 rounded-lg bg-surface-2 p-3 text-ink">{lead.evidence}</p> : null}
            {lead.reason ? <p className="mt-1 text-ink">Why: {lead.reason}</p> : null}
            {lead.source_url ? (
              <a href={lead.source_url} target="_blank" rel="noopener noreferrer" className="mt-1 inline-flex items-center gap-1 text-accent hover:underline">
                {lead.source ? `${lead.source} · ` : ""}{hostOf(lead.source_url)} <ExternalLink className="size-3" aria-hidden />
              </a>
            ) : (
              <p className="mt-1">{lead.source ?? "No public source recorded."}</p>
            )}
            {lead.captured_at ? <p className="text-[12px] text-muted">Found {ago(lead.captured_at)}</p> : null}
          </section>
          <section>
            <p className="text-[11px] font-semibold tracking-wider text-muted uppercase">Score breakdown (fixed rules)</p>
            {lead.score_breakdown?.length ? (
              <ul className="mt-1.5 space-y-1">
                {lead.score_breakdown.map((b, i) => (
                  <li key={i} className="font-mono text-[12px]">{b}</li>
                ))}
              </ul>
            ) : (
              <p className="mt-1 text-muted">No rule matched.</p>
            )}
          </section>
          <section className="space-y-0.5">
            <p className="text-[11px] font-semibold tracking-wider text-muted uppercase">Details</p>
            <p>Budget: {lead.budget !== null && lead.budget !== undefined ? num(lead.budget) : "not stated"}</p>
            <p>Timeline: {lead.timeline_days !== null && lead.timeline_days !== undefined ? `${lead.timeline_days} days` : "not stated"}</p>
            <p>Status: {lead.status ?? "—"} · CRM: {lead.crm_status ?? "not sent"}</p>
            <p className="font-mono text-[11px] text-muted">{lead.lead_id}</p>
          </section>
        </div>
      ) : null}
    </Drawer>
  );
}

export default function LeadsPage() {
  const q = useLeads();
  const [filter, setFilter] = useState<Filter>("all");
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<LeadRow | null>(null);
  const data = q.data;
  const needle = search.trim().toLowerCase();
  const rows = useMemo(
    () =>
      (data?.items ?? [])
        .filter((l) => filter === "all" || l.category === filter)
        .filter((l) => !needle || [l.name, l.company, l.email, l.phone, l.city, l.course, l.owner, l.source].some((v) => String(v ?? "").toLowerCase().includes(needle)))
        .sort((a, b) => (b.score ?? -1) - (a.score ?? -1)),
    [data, filter, needle],
  );

  return (
    <div className="w-full max-w-none">
      <PageHeader
        title="Leads"
        subtitle="Found and scored automatically by the Lead Room. Click a lead to see where it came from and why it scored what it did."
        actions={
          <Link href="/teams/leads" className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-accent-solid px-2.5 text-[13px] font-medium text-accent-ink shadow-sm hover:bg-accent-2">
            Lead Room <ArrowRight className="size-3.5" />
          </Link>
        }
      />
      {q.isPending ? (
        <Skeleton className="h-80 rounded-xl" />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !data?.dataset_id || !data.items.length ? (
        <Card>
          <EmptyState
            icon={<Target />}
            title="No leads yet"
            body={
              data?.dataset_id
                ? "Autopilot will fill this page. Leave the Lead Room's Autopilot switched on and new leads appear here by themselves."
                : "Activate the Lead Room and switch Autopilot on. It finds leads on its own and they appear here."
            }
            action={
              <Link href="/teams/leads" className="text-[13px] font-medium text-accent hover:underline">
                {data?.dataset_id ? "Open the Lead Room" : "Set up the Lead Room"}
              </Link>
            }
          />
        </Card>
      ) : (
        <div className="space-y-4">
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
              <SearchInput value={search} onChange={setSearch} placeholder="Search name, company, email, city, owner" className="ml-auto w-full sm:w-72" />
            </div>
            {rows.length ? (
              <div className="overflow-x-auto">
                <table className="data-table w-full min-w-[900px] text-[13px]">
                  <thead>
                    <tr>
                      <th className={th}>Lead</th>
                      <th className={th}>Company</th>
                      <th className={th}>Score</th>
                      <th className={th}>Category</th>
                      <th className={th}>Email</th>
                      <th className={th}>Source</th>
                      <th className={th}>Owner</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((l) => (
                      <tr key={l.lead_id} className="cursor-pointer" onClick={() => setSelected(l)}>
                        <td className={cn(td, "max-w-[220px] truncate font-medium text-ink")}>{l.name || l.company || l.email || l.phone || l.lead_id}</td>
                        <td className={cn(td, "max-w-[200px] truncate text-ink-2")}>{l.company ?? "—"}</td>
                        <td className={td}><ScoreCell score={l.score} /></td>
                        <td className={td}>{l.category ? <Badge tone={CATEGORY_TONE[l.category] ?? "neutral"}>{l.category}</Badge> : <span className="text-muted">—</span>}</td>
                        <td className={cn(td, "max-w-[220px]")}><EmailStatus lead={l} /></td>
                        <td className={cn(td, "max-w-[180px] truncate text-[12.5px] text-ink-2")}>{l.source_url ? hostOf(l.source_url) : l.source ?? "—"}</td>
                        <td className={cn(td, "text-ink-2")}>{l.owner ?? <span className="text-muted">unassigned</span>}</td>
                      </tr>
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
      <LeadDrawer lead={selected} onClose={() => setSelected(null)} />
    </div>
  );
}
