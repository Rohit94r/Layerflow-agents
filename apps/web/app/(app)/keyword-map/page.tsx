"use client";

// Keyword map: the Keyword & Locale Engine's real output (datasets seo-keyword-map + seo-page-plan). One URL per
// keyword cluster; pages without enough real local data are held back by the doorway-page guard (needs_data).
import { ArrowRight, ExternalLink, KeyRound, ShieldAlert } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";
import { FilterChips, SearchInput } from "@/components/platform/kit";
import { Badge, Card, EmptyState, ErrorState, PageHeader, Select, Skeleton, Stat, Tabs, cn, td, th } from "@/components/ui";
import { useKeywordMap } from "@/lib/aentazo-api";
import type { KeywordRow, PagePlanRow } from "@/lib/aentazo-types";
import { num, titleCase } from "@/lib/format";

type View = "plan" | "keywords";
type Ready = "all" | "ready" | "needs_data";
const ROW_LIMIT = 300;

function pathOf(url: string | null): string {
  if (!url) return "—";
  try {
    return new URL(url).pathname || "/";
  } catch {
    return url;
  }
}

function UrlCell({ url }: { url: string | null }) {
  if (!url) return <span className="text-muted">—</span>;
  return (
    <a href={url} target="_blank" rel="noopener noreferrer" className="inline-flex max-w-[260px] items-center gap-1 truncate font-mono text-[12px] text-ink-2 hover:text-accent" title={url}>
      <span className="truncate">{pathOf(url)}</span>
      <ExternalLink className="size-3 shrink-0" aria-hidden />
    </a>
  );
}

function DataStatus({ row }: { row: PagePlanRow }) {
  if (row.needs_data)
    return (
      <Badge tone="warn" title="Doorway-page guard: this page is not created until the local dataset has enough real fields for this city (see 'missing').">
        <ShieldAlert className="size-3" /> Needs local data
      </Badge>
    );
  return <Badge tone="ok">Ready to build</Badge>;
}

function PlanTable({ rows }: { rows: PagePlanRow[] }) {
  if (!rows.length) return <EmptyState title="No pages match these filters" />;
  return (
    <div className="overflow-x-auto">
      <table className="data-table w-full min-w-[980px] text-[13px]">
        <thead>
          <tr>
            <th className={th}>Page (cluster)</th>
            <th className={th}>City · course</th>
            <th className={th}>Target URL</th>
            <th className={th}>Canonical</th>
            <th className={th}>Parent hub</th>
            <th className={th}>Local fields</th>
            <th className={cn(th, "text-right")}>Priority</th>
            <th className={th}>Status</th>
          </tr>
        </thead>
        <tbody>
          {rows.slice(0, ROW_LIMIT).map((r) => (
            <tr key={r.cluster_id}>
              <td className={td}>
                <p className="font-medium text-ink">{r.primary_keyword}</p>
                <p className="mt-0.5 font-mono text-[11px] text-muted">
                  {r.cluster_id} · {r.keywords.length} keyword{r.keywords.length === 1 ? "" : "s"}
                  {r.page_type ? ` · ${r.page_type}` : ""}
                </p>
              </td>
              <td className={cn(td, "text-ink-2")}>
                {r.city ? titleCase(r.city) : "—"}
                {r.course ? <span className="text-muted"> · {r.course.toUpperCase()}</span> : null}
              </td>
              <td className={td}>
                <UrlCell url={r.target_url} />
              </td>
              <td className={td}>
                {r.canonical && r.canonical === r.target_url ? (
                  <Badge title={r.canonical}>Self-canonical</Badge>
                ) : (
                  <UrlCell url={r.canonical} />
                )}
              </td>
              <td className={td}>
                <UrlCell url={r.parent_url} />
              </td>
              <td className={td}>
                <div className="flex max-w-[260px] flex-wrap gap-1">
                  {r.local_fields.map((f) => (
                    <Badge key={`have-${f}`} tone="ok">
                      {f.replace(/_/g, " ")}
                    </Badge>
                  ))}
                  {r.missing_fields.map((f) => (
                    <Badge key={`miss-${f}`} tone="warn" title="Missing in the local dataset for this city">
                      no {f.replace(/_/g, " ")}
                    </Badge>
                  ))}
                  {!r.local_fields.length && !r.missing_fields.length ? <span className="text-muted">—</span> : null}
                </div>
              </td>
              <td className={cn(td, "text-right text-ink-2 tabular")}>{r.priority ?? "—"}</td>
              <td className={td}>
                <DataStatus row={r} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {rows.length > ROW_LIMIT ? <p className="px-4 py-3 text-[12px] text-muted">Showing {ROW_LIMIT} of {num(rows.length)}. Open the dataset for the full list.</p> : null}
    </div>
  );
}

function KeywordTable({ rows }: { rows: KeywordRow[] }) {
  if (!rows.length) return <EmptyState title="No keywords match these filters" />;
  return (
    <div className="overflow-x-auto">
      <table className="data-table w-full min-w-[880px] text-[13px]">
        <thead>
          <tr>
            <th className={th}>Keyword</th>
            <th className={th}>City</th>
            <th className={th}>Course</th>
            <th className={th}>Intent</th>
            <th className={th}>Cluster</th>
            <th className={th}>Target page</th>
            <th className={cn(th, "text-right")}>Priority</th>
            <th className={th}>Source</th>
          </tr>
        </thead>
        <tbody>
          {rows.slice(0, ROW_LIMIT).map((r) => (
            <tr key={r.keyword}>
              <td className={cn(td, "font-medium text-ink")}>
                {r.keyword}
                {r.needs_data ? (
                  <Badge tone="warn" className="ml-2" title="Its page is held back until there is enough real local data">
                    needs data
                  </Badge>
                ) : null}
              </td>
              <td className={cn(td, "text-ink-2")}>{r.city ? titleCase(r.city) : "—"}</td>
              <td className={cn(td, "text-ink-2")}>{r.course ? r.course.toUpperCase() : "—"}</td>
              <td className={td}>{r.intent ? <Badge tone={r.intent === "transactional" ? "accent" : r.intent === "commercial" ? "info" : "neutral"}>{r.intent}</Badge> : "—"}</td>
              <td className={cn(td, "font-mono text-[11.5px] text-muted")}>{r.cluster_id ?? "—"}</td>
              <td className={td}>
                <UrlCell url={r.target_url} />
              </td>
              <td className={cn(td, "text-right text-ink-2 tabular")}>{r.priority ?? "—"}</td>
              <td className={cn(td, "text-ink-2")}>{r.source ?? "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {rows.length > ROW_LIMIT ? <p className="px-4 py-3 text-[12px] text-muted">Showing {ROW_LIMIT} of {num(rows.length)}. Open the dataset for the full list.</p> : null}
    </div>
  );
}

export default function KeywordMapPage() {
  const q = useKeywordMap();
  const [view, setView] = useState<View>("plan");
  const [city, setCity] = useState("");
  const [intent, setIntent] = useState("");
  const [ready, setReady] = useState<Ready>("all");
  const [search, setSearch] = useState("");
  const data = q.data;

  const cities = useMemo(() => {
    const set = new Set<string>();
    for (const r of data?.page_plan ?? []) if (r.city) set.add(r.city);
    for (const r of data?.items ?? []) if (r.city) set.add(r.city);
    return [...set].sort();
  }, [data]);
  const intents = useMemo(() => Object.keys(data?.stats.intents ?? {}).sort(), [data]);
  const needle = search.trim().toLowerCase();

  const plan = useMemo(
    () =>
      (data?.page_plan ?? []).filter(
        (r) =>
          (!city || r.city === city) &&
          (ready === "all" || (ready === "needs_data" ? Boolean(r.needs_data) : !r.needs_data)) &&
          (!needle || String(r.primary_keyword ?? "").toLowerCase().includes(needle) || r.keywords.some((k) => k.toLowerCase().includes(needle))),
      ),
    [data, city, ready, needle],
  );
  const keywords = useMemo(
    () =>
      (data?.items ?? []).filter(
        (r) =>
          (!city || r.city === city) &&
          (!intent || r.intent === intent) &&
          (ready === "all" || (ready === "needs_data" ? Boolean(r.needs_data) : !r.needs_data)) &&
          (!needle || String(r.keyword ?? "").toLowerCase().includes(needle)),
      ),
    [data, city, intent, ready, needle],
  );
  const planReady = (data?.page_plan ?? []).filter((r) => !r.needs_data).length;

  return (
    <div className="mx-auto max-w-[1280px]">
      <PageHeader
        title="Keyword map"
        subtitle="Every keyword the Keyword & Locale Engine planned. Variants share one page per cluster, and a city page is only built when your local dataset has enough real fields for it."
        actions={
          <>
            {data?.dataset_id ? (
              <Link href={`/datasets/${data.dataset_id}`} className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-line bg-surface px-2.5 text-[13px] font-medium text-ink shadow-sm hover:border-line-strong">
                Keyword dataset
              </Link>
            ) : null}
            <Link href="/teams/seo/keyword_locale" className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-accent-solid px-2.5 text-[13px] font-medium text-accent-ink shadow-sm hover:bg-accent-2">
              Open the engine <ArrowRight className="size-3.5" />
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
            icon={<KeyRound />}
            title="The SEO room is not active in this workspace"
            body="Activate the SEO room to create the keyword map and page plan datasets. They start empty: the engine fills them from your cities, courses and templates."
            action={
              <Link href="/teams/seo" className="text-[13px] font-medium text-accent hover:underline">
                Go to the SEO room
              </Link>
            }
          />
        </Card>
      ) : !data.items.length && !data.page_plan.length ? (
        <Card>
          <EmptyState
            icon={<KeyRound />}
            title="No keyword map yet"
            body="Set your cities, courses and seed templates on the Keyword & Locale Engine, then run it. Results appear here as soon as the run finishes."
            action={
              <Link href="/teams/seo/keyword_locale" className="text-[13px] font-medium text-accent hover:underline">
                Configure and run the engine
              </Link>
            }
          />
        </Card>
      ) : (
        <div className="space-y-6">
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            <Stat label="Keywords" value={num(data.stats.keywords)} />
            <Stat label="Pages planned (clusters)" value={num(data.stats.clusters)} hint={`${num(planReady)} ready to build`} />
            <Stat label="Held back: needs local data" value={num(data.stats.needs_data)} tone={data.stats.needs_data ? "bad" : undefined} hint="Doorway-page guard" />
            <Stat label="Cities covered" value={num(data.stats.cities)} />
          </div>

          <Card className="overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-3 px-5 pt-3">
              <Tabs<View>
                className="-mb-px border-b-0"
                value={view}
                onChange={setView}
                tabs={[
                  { value: "plan", label: "Page plan", count: data.page_plan.length },
                  { value: "keywords", label: "Keywords", count: data.items.length },
                ]}
              />
            </div>
            <div className="flex flex-wrap items-center gap-3 border-y border-line bg-surface-2/40 px-5 py-3">
              <SearchInput value={search} onChange={setSearch} placeholder="Search keywords" className="w-full sm:w-64" />
              <Select value={city} onChange={(e) => setCity(e.target.value)} className="w-44" aria-label="City">
                <option value="">All cities</option>
                {cities.map((c) => (
                  <option key={c} value={c}>
                    {titleCase(c)}
                  </option>
                ))}
              </Select>
              {view === "keywords" ? (
                <Select value={intent} onChange={(e) => setIntent(e.target.value)} className="w-44" aria-label="Intent">
                  <option value="">All intents</option>
                  {intents.map((i) => (
                    <option key={i} value={i}>
                      {titleCase(i)} ({data.stats.intents[i]})
                    </option>
                  ))}
                </Select>
              ) : null}
              <FilterChips<Ready>
                value={ready}
                onChange={setReady}
                options={[
                  { value: "all", label: "All" },
                  { value: "ready", label: "Ready" },
                  { value: "needs_data", label: "Needs data" },
                ]}
              />
            </div>
            {view === "plan" ? <PlanTable rows={plan} /> : <KeywordTable rows={keywords} />}
          </Card>

          <p className="text-[12.5px] text-muted">
            Coverage, not rankings: this map shows which searches have a planned page and which wait for real local data. Search engines decide rankings.
          </p>
        </div>
      )}
    </div>
  );
}
