"use client";

// Everything a room produced, from real rows only: the datasets it fills, the articles it wrote and each agent's
// report for the latest run. One click downloads all of it as an Excel workbook.

import { Download } from "lucide-react";
import { useState } from "react";
import { StatusPill } from "@/components/platform/kit";
import { Markdown } from "@/components/platform/kit";
import { Badge, Button, Card, CardHeader, Tabs } from "@/components/ui";
import { useTeamResults } from "@/lib/aentazo-api";
import type { ResultsArticle, ResultsTable } from "@/lib/aentazo-types";
import { ago, dateTime } from "@/lib/format";

function Table({ t }: { t: ResultsTable }) {
  if (!t.rows.length) {
    return <p className="p-5 text-[13px] text-muted">No {t.name.toLowerCase()} yet. It fills in as the agents run.</p>;
  }
  return (
    <div className="max-h-[460px] overflow-auto">
      <table className="w-full text-[12.5px]">
        <thead className="sticky top-0 bg-surface-2 text-left text-[11.5px] tracking-wide text-muted uppercase">
          <tr>
            {t.columns.map((c) => (
              <th key={c.key} className="px-3 py-2 font-medium whitespace-nowrap">{c.label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {t.rows.map((r, i) => (
            <tr key={i} className="border-t border-line align-top">
              {t.columns.map((c) => (
                <td key={c.key} className="max-w-[320px] px-3 py-1.5 break-words text-ink-2">{r[c.key] === null || r[c.key] === "" ? "—" : String(r[c.key])}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Articles({ items }: { items: ResultsArticle[] }) {
  const [open, setOpen] = useState<string | null>(null);
  if (!items.length) return <p className="p-5 text-[13px] text-muted">No articles yet. The Blog Writer saves each article here, with its SEO tags, images and quality score.</p>;
  return (
    <ul className="divide-y divide-line">
      {items.map((a) => (
        <li key={a.id} className="p-4">
          <button type="button" className="w-full text-left" onClick={() => setOpen(open === a.id ? null : a.id)}>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[14px] font-semibold text-ink">{a.title}</span>
              <Badge tone={a.status === "published" ? "ok" : a.status === "rejected" ? "bad" : "neutral"}>{a.status}</Badge>
              <span className="text-[12px] text-muted">{a.words} words · {a.images} image(s){a.quality_score != null ? ` · quality ${a.quality_score}` : ""}{a.citability != null ? ` · answer-engine ${a.citability}/100` : ""}{a.article_type ? ` · ${a.article_type}` : ""}</span>
            </div>
            <p className="mt-1 text-[12.5px] text-ink-2">{a.meta_description || a.summary}</p>
            <p className="mt-1 text-[12px] text-muted">
              {a.published_at ? `Posted ${dateTime(a.published_at, "d MMM yyyy, HH:mm")}` : "Not posted yet"}
              {a.created_at ? ` · written ${dateTime(a.created_at, "d MMM yyyy, HH:mm")}` : ""}
            </p>
          </button>
          {open === a.id ? (
            <div className="mt-3 space-y-2 rounded-lg border border-line bg-surface-2 p-3.5">
              <p className="text-[12px] text-muted">Title tag: <span className="text-ink-2">{a.title_tag || "—"}</span> · Tags: {a.tags.join(", ") || "—"}</p>
              {a.editorial.information_gain?.length ? <p className="text-[12px] text-muted">Adds: <span className="text-ink-2">{a.editorial.information_gain.join(" · ")}</span></p> : null}
              {a.editorial.title_options?.length ? (
                <div className="text-[12px] text-muted">
                  Headline options:
                  <ul className="mt-1 list-inside list-disc text-ink-2">
                    {a.editorial.title_options.map((o) => (
                      <li key={o.title} className={o.score < 0 ? "line-through opacity-60" : ""}>{o.title} <span className="text-muted">({o.score < 0 ? "rejected" : `${o.score}/100`})</span></li>
                    ))}
                  </ul>
                </div>
              ) : null}
              {a.editorial.citability?.missing?.length ? <p className="text-[12px] text-amber-700">Weak for AI answers: {a.editorial.citability.missing.join("; ")}</p> : null}
              {a.quality_problems.length ? <p className="text-[12px] text-amber-700">Held back by the quality gate: {a.quality_problems.join("; ")}</p> : null}
              {a.quality_flags.length ? <p className="text-[12px] text-amber-700">Quality flags: {a.quality_flags.join(", ")}</p> : null}
              {a.live_url ? <p className="text-[12px]">Live: <a className="underline" href={a.live_url} target="_blank" rel="noreferrer">{a.live_url}</a></p> : null}
              <Markdown text={a.body || a.summary} />
            </div>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

export function RoomResults({ teamKey }: { teamKey: string }) {
  const q = useTeamResults(teamKey);
  const [tab, setTab] = useState<string>("reports");
  const d = q.data;
  if (!d) return null;
  const tabs = [
    { value: "reports", label: "Agent reports", count: d.reports.length },
    ...(d.team === "seo" ? [{ value: "articles", label: "Articles", count: d.articles.length }] : []),
    ...d.tables.map((t) => ({ value: t.slug, label: t.name, count: t.rows.length })),
  ];
  const table = d.tables.find((t) => t.slug === tab);
  return (
    <Card>
      <CardHeader
        title="Results"
        subtitle={d.run ? `From the latest run, ${ago(d.run.created_at)}. Everything here is saved in your database.` : "Nothing has run yet. Results appear here as the agents work."}
        actions={
          <a href={`/api/v1/teams/${teamKey}/export.xlsx`} download>
            <Button size="sm" variant="secondary" icon={<Download className="size-3.5" aria-hidden />}>Download Excel</Button>
          </a>
        }
      />
      <div className="px-4">
        <Tabs value={tab} onChange={setTab} tabs={tabs} />
      </div>
      {tab === "reports" ? (
        d.reports.length ? (
          <ul className="divide-y divide-line">
            {d.reports.map((r, i) => (
              <li key={i} className="p-4">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-[13.5px] font-semibold text-ink">{r.agent}</span>
                  {r.status ? <StatusPill status={r.status} /> : null}
                  <span className="text-[12px] text-muted">{r.items_out ?? 0} item(s) · {Math.round((r.duration_ms ?? 0) / 1000)}s</span>
                </div>
                {r.error ? <p className="mt-1 text-[12.5px] text-red-700">{r.error}</p> : null}
                {r.report ? <div className="mt-2"><Markdown text={r.report} /></div> : null}
              </li>
            ))}
          </ul>
        ) : (
          <p className="p-5 text-[13px] text-muted">Run a workflow to see each agent&apos;s report.</p>
        )
      ) : tab === "articles" ? (
        <Articles items={d.articles} />
      ) : table ? (
        <Table t={table} />
      ) : null}
    </Card>
  );
}
