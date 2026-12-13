"use client";

// A dataset as a readable report: one card per row with its picture, every field and the page it was scraped from.
// "Download PDF" prints it (the browser saves it as a PDF, pictures included). ?print=1 opens the print dialog directly.

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Download, ExternalLink, Printer } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useMemo } from "react";
import { formatFieldText } from "@/components/platform/comparison-table";
import { ExportMenu } from "@/components/platform/dataset-export";
import { Button, QueryView, Skeleton } from "@/components/ui";
import { get } from "@/lib/api";
import { dateTime, hostOf, num } from "@/lib/format";
import type { Dataset, DatasetRecord, Paged } from "@/lib/platform-types";

const IMG = /^https?:\/\/\S+\.(jpe?g|png|webp|gif|avif)(\?\S*)?$/i;
const IMG_KEYS = ["image", "image_url", "thumbnail", "thumb_url", "photo", "picture", "og_image", "src"];

function pictureOf(data: Record<string, unknown>): string | null {
  for (const k of IMG_KEYS) if (typeof data[k] === "string" && String(data[k]).startsWith("http")) return String(data[k]);
  for (const v of Object.values(data)) if (typeof v === "string" && IMG.test(v)) return v;
  return null;
}

async function allRecords(id: string): Promise<DatasetRecord[]> {
  const out: DatasetRecord[] = [];
  for (let offset = 0; offset < 5000; offset += 500) {
    const page = await get<Paged<DatasetRecord>>(`/datasets/${id}/records`, { limit: 500, offset });
    out.push(...page.items);
    if (page.items.length < 500 || out.length >= page.total) break;
  }
  return out;
}

export default function DatasetReportPage() {
  const { id } = useParams<{ id: string }>();
  const ds = useQuery({ queryKey: ["datasets", id], queryFn: () => get<Dataset>(`/datasets/${id}`), enabled: !!id });
  const recs = useQuery({ queryKey: ["datasets", id, "all-records"], queryFn: () => allRecords(id), enabled: !!id });
  const ready = !!ds.data && !!recs.data;

  useEffect(() => {
    if (!ready || new URLSearchParams(window.location.search).get("print") !== "1") return;
    const t = setTimeout(() => window.print(), 900); // let the pictures load first
    return () => clearTimeout(t);
  }, [ready]);

  return (
    <div className="mx-auto w-full max-w-[1100px]">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3 print:hidden">
        <Link href={`/datasets/${id}`} className="inline-flex items-center gap-1.5 text-[12.5px] text-muted hover:text-ink">
          <ArrowLeft className="size-3.5" /> Back to the table
        </Link>
        <span className="flex items-center gap-2">
          {ds.data ? <ExportMenu id={ds.data.id} size="sm" /> : null}
          <Button variant="primary" icon={<Printer className="size-3.5" />} onClick={() => window.print()} disabledReason={ready ? null : "Loading…"}>
            Download PDF
          </Button>
        </span>
      </div>
      <QueryView query={ds} skeleton={<Skeleton className="h-96 rounded-xl" />}>
        {(d) => <Report ds={d} records={recs.data} />}
      </QueryView>
    </div>
  );
}

function Report({ ds, records }: { ds: Dataset; records: DatasetRecord[] | undefined }) {
  const fields = ds.fields;
  const withPics = useMemo(() => (records ?? []).filter((r) => pictureOf(r.data)).length, [records]);
  return (
    <article className="space-y-4">
      <header className="rounded-2xl border border-line bg-surface p-5">
        <p className="text-[12px] font-semibold tracking-wide text-accent uppercase">Dataset report</p>
        <h1 className="mt-1 text-[24px] font-semibold tracking-tight text-ink">{ds.name}</h1>
        {ds.description ? <p className="mt-1 text-[13px] text-ink-2">{ds.description}</p> : null}
        <p className="mt-2 text-[12.5px] text-muted">
          {records ? `${num(records.length)} rows` : "Loading rows…"} · {fields.length} fields · {withPics} with a picture · made {dateTime(new Date().toISOString())}
        </p>
      </header>
      {!records ? (
        <Skeleton className="h-96 rounded-xl" />
      ) : records.length === 0 ? (
        <p className="rounded-xl border border-line bg-surface p-6 text-center text-[13px] text-muted">No rows yet. The room fills this dataset on its next run.</p>
      ) : (
        <ol className="grid gap-3 md:grid-cols-2 print:grid-cols-2">
          {records.map((r, i) => {
            const pic = pictureOf(r.data);
            const title = String(r.data[ds.key_field] ?? r.key);
            return (
              <li key={r.id} className="overflow-hidden rounded-xl border border-line bg-surface break-inside-avoid">
                {pic ? (
                  // eslint-disable-next-line @next/next/no-img-element -- scraped pictures come from any host
                  <img src={pic} alt={title} loading="eager" className="h-40 w-full border-b border-line object-cover" />
                ) : null}
                <div className="p-3.5">
                  <p className="text-[11px] text-muted">#{i + 1}</p>
                  <p className="text-[14px] leading-snug font-semibold break-words text-ink">{title}</p>
                  <dl className="mt-2 grid grid-cols-[minmax(0,130px)_minmax(0,1fr)] gap-x-3 gap-y-1 text-[12px]">
                    {fields
                      .filter((f) => f.key !== ds.key_field && r.data[f.key] !== undefined && r.data[f.key] !== null && r.data[f.key] !== "")
                      .map((f) => (
                        <div key={f.key} className="contents">
                          <dt className="truncate text-muted">{f.label}</dt>
                          <dd className="break-words text-ink-2">{formatFieldText(f, r.data[f.key])}</dd>
                        </div>
                      ))}
                  </dl>
                  <p className="mt-2 text-[11.5px] text-muted">
                    {r.source_url ? (
                      <a href={r.source_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-0.5 text-accent hover:underline">
                        {hostOf(r.source_url)} <ExternalLink className="size-3 print:hidden" />
                      </a>
                    ) : (
                      "Built by the agents"
                    )}
                    {" · "}updated {dateTime(r.updated_at, "d MMM yyyy, HH:mm")}
                  </p>
                </div>
              </li>
            );
          })}
        </ol>
      )}
      <p className="hidden text-center text-[11px] text-muted print:block">
        <Download className="inline size-3" /> Exported from LayerFlow
      </p>
    </article>
  );
}
