"use client";

// "What we collected": the pictures the agents read from the client's website, placed in blogs or scraped, and the rows
// they scraped with the page each came from. Real rows only (GET /collected).

import { useQuery } from "@tanstack/react-query";
import { ExternalLink, ImageIcon, Printer } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";
import { Empty, FilterChips, Kpi, SearchInput } from "@/components/platform/kit";
import { Badge, Button, Card, Drawer, PageHeader, QueryView, Skeleton, Tabs } from "@/components/ui";
import type { CollectedOut, CollectedPicture } from "@/lib/dashboard-types";
import { get } from "@/lib/api";
import { ago, dateTime, num } from "@/lib/format";
import { useWorkspace } from "@/lib/workspace";

type Tab = "pictures" | "rows";
type Src = "all" | CollectedPicture["source"];
const SRC_LABEL: Record<CollectedPicture["source"], string> = { blog: "In a blog", website: "From your website", uploaded: "Uploaded by you", scraped: "Scraped" };

function cell(v: unknown): string {
  if (v === null || v === undefined || v === "") return "—";
  if (Array.isArray(v)) return v.map(String).join(", ");
  if (typeof v === "boolean") return v ? "Yes" : "No";
  return String(v);
}

export default function CollectedPage() {
  const ws = useWorkspace();
  const [tab, setTab] = useState<Tab>("pictures");
  const [src, setSrc] = useState<Src>("all");
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState<CollectedPicture | null>(null);
  const query = useQuery({ queryKey: ["collected", ws.slug], queryFn: () => get<CollectedOut>("/collected", { limit: 500 }), refetchInterval: 60_000 });
  const q = search.trim().toLowerCase();

  return (
    <div className="w-full max-w-none">
      <PageHeader
        title="What we collected"
        subtitle="Every picture and every page the agents read, placed or scraped, with where it came from. Nothing here is made up: it fills from real runs."
        actions={
          <Button icon={<Printer className="size-3.5" />} onClick={() => window.print()}>
            Save as PDF
          </Button>
        }
      />
      <QueryView query={query} skeleton={<Skeleton className="h-96 rounded-xl" />}>
        {(d) => {
          const pictures = d.pictures.filter((p) => (src === "all" || p.source === src) && (!q || `${p.label} ${p.detail} ${p.page ?? ""}`.toLowerCase().includes(q)));
          const rows = d.rows.filter((r) => !q || `${r.title} ${r.dataset} ${r.host} ${r.room?.name ?? ""}`.toLowerCase().includes(q));
          const counts = d.pictures.reduce<Record<string, number>>((m, p) => ((m[p.source] = (m[p.source] ?? 0) + 1), m), {});
          return (
            <div className="space-y-5">
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                <Kpi label="Pictures" value={num(d.counts.pictures)} hint={`${counts.blog ?? 0} in blogs · ${counts.website ?? 0} from your site`} />
                <Kpi label="Scraped rows" value={num(d.counts.rows)} hint="Latest first" tone="accent" />
                <Kpi label="Websites read" value={num(d.counts.sites)} />
                <Kpi label="Latest" value={d.rows[0]?.updated_at ? ago(d.rows[0].updated_at) : "—"} hint={d.rows[0]?.updated_at ? dateTime(d.rows[0].updated_at) : "Nothing yet"} />
              </div>
              <div className="flex flex-wrap items-end justify-between gap-3 print:hidden">
                <Tabs<Tab>
                  value={tab}
                  onChange={setTab}
                  tabs={[
                    { value: "pictures", label: "Pictures", count: d.pictures.length },
                    { value: "rows", label: "Scraped pages & rows", count: d.rows.length },
                  ]}
                />
                <SearchInput value={search} onChange={setSearch} placeholder="Search…" className="w-64" />
              </div>
              {tab === "pictures" ? (
                <>
                  <div className="print:hidden">
                    <FilterChips<Src>
                      value={src}
                      onChange={setSrc}
                      options={[
                        { value: "all", label: "All", count: d.pictures.length },
                        ...(Object.keys(SRC_LABEL) as CollectedPicture["source"][]).filter((k) => counts[k]).map((k) => ({ value: k, label: SRC_LABEL[k], count: counts[k] })),
                      ]}
                    />
                  </div>
                  {pictures.length ? (
                    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
                      {pictures.map((p) => (
                        <button key={p.url} type="button" onClick={() => setOpen(p)} className="group overflow-hidden rounded-xl border border-line bg-surface text-left shadow-sm break-inside-avoid hover:border-line-strong">
                          <span className="block aspect-[4/3] overflow-hidden bg-surface-2">
                            {/* eslint-disable-next-line @next/next/no-img-element -- pictures come from any host */}
                            <img src={p.url} alt={p.label} loading="lazy" className="size-full object-cover transition-transform group-hover:scale-[1.03]" />
                          </span>
                          <span className="block p-2.5">
                            <Badge tone={p.source === "blog" ? "ok" : p.source === "scraped" ? "info" : "accent"}>{SRC_LABEL[p.source]}</Badge>
                            <span className="mt-1 line-clamp-2 block text-[12.5px] leading-snug text-ink">{p.label || "No description"}</span>
                          </span>
                        </button>
                      ))}
                    </div>
                  ) : (
                    <Empty icon={<ImageIcon />} title="No pictures yet" body="Run the SEO Room: it reads your website's pictures and places one in every blog." />
                  )}
                </>
              ) : rows.length ? (
                <Card className="overflow-hidden">
                  <ul className="divide-y divide-line">
                    {rows.map((r) => (
                      <li key={r.id} className="flex gap-3 p-3.5 break-inside-avoid">
                        {r.image ? (
                          // eslint-disable-next-line @next/next/no-img-element -- scraped pictures come from any host
                          <img src={r.image} alt="" loading="lazy" className="size-16 shrink-0 rounded-lg border border-line object-cover" />
                        ) : null}
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <Link href={`/datasets/${r.dataset_id}`} className="text-[13.5px] font-semibold text-ink hover:text-accent hover:underline">
                              {r.title}
                            </Link>
                            {r.room ? (
                              <span className="inline-flex items-center gap-1 text-[11.5px] text-muted">
                                <span className="size-2 rounded-full" style={{ background: r.room.color }} /> {r.room.name}
                              </span>
                            ) : null}
                            <span className="text-[11.5px] text-muted">· {r.dataset}</span>
                          </div>
                          <p className="mt-1 line-clamp-2 text-[12px] text-ink-2">
                            {Object.entries(r.fields)
                              .filter(([k]) => k !== "title" && k !== "name")
                              .slice(0, 5)
                              .map(([k, v]) => `${k.replace(/_/g, " ")}: ${cell(v)}`)
                              .join(" · ")}
                          </p>
                          <p className="mt-1 text-[11.5px] text-muted">
                            {r.source_url ? (
                              <a href={r.source_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-0.5 text-accent hover:underline">
                                {r.host || r.source_url} <ExternalLink className="size-3" />
                              </a>
                            ) : (
                              "Built by the agents"
                            )}
                            {r.updated_at ? ` · ${dateTime(r.updated_at, "d MMM yyyy, HH:mm")}` : ""}
                          </p>
                        </div>
                      </li>
                    ))}
                  </ul>
                </Card>
              ) : (
                <Empty icon={<ImageIcon />} title="Nothing scraped yet" body="Rows appear here as soon as a room saves them." />
              )}
            </div>
          );
        }}
      </QueryView>
      {open ? (
        <Drawer open onClose={() => setOpen(null)} title={open.label || "Picture"} width="w-[640px]">
          <div className="space-y-3">
            {/* eslint-disable-next-line @next/next/no-img-element -- pictures come from any host */}
            <img src={open.url} alt={open.label} className="w-full rounded-xl border border-line" />
            <p className="text-[13px] text-ink-2">
              <Badge tone="accent">{SRC_LABEL[open.source]}</Badge> {open.detail}
            </p>
            {open.page ? (
              <p className="text-[12.5px]">
                Found on{" "}
                <a href={open.page} target="_blank" rel="noreferrer" className="text-accent hover:underline">
                  {open.page}
                </a>
              </p>
            ) : null}
            <p className="text-[12.5px]">
              <a href={open.url} target="_blank" rel="noreferrer" className="text-accent hover:underline">
                Open the full-size picture
              </a>
              {open.content_id ? (
                <>
                  {" · "}
                  <Link href={`/content/${open.content_id}`} className="text-accent hover:underline">
                    Open the blog it is in
                  </Link>
                </>
              ) : null}
            </p>
          </div>
        </Drawer>
      ) : null}
    </div>
  );
}
