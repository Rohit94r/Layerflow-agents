"use client";
import { ExternalLink } from "lucide-react";
import Link from "next/link";
import { Drawer } from "@/components/ui";
import { Markdown, StatusPill } from "@/components/platform/kit";
import { dateTime } from "@/lib/format";
import type { ContentItem } from "@/lib/platform-types";
import { Cell, type SheetColumn, type SheetRow } from "./sheet";

export function RecordDrawer({ row, columns, title, onClose }: { row: SheetRow | null; columns: SheetColumn[]; title: string; onClose: () => void }) {
  return (
    <Drawer open={!!row} onClose={onClose} title={title}>
      {row ? (
        <dl className="space-y-3">
          {columns.map((c) => (
            <div key={c.key}>
              <dt className="mb-0.5 text-[11px] font-semibold tracking-wider text-muted uppercase">{c.label}</dt>
              <dd className="text-[13px] text-ink">
                <Cell col={c} value={row[c.key]} expanded />
              </dd>
            </div>
          ))}
        </dl>
      ) : null}
    </Drawer>
  );
}

const bodyOf = (c: ContentItem) => (c.variants.find((v) => v.format === "blog_post") ?? c.variants.find((v) => v.format === "article") ?? c.variants[0])?.body ?? "";

export function ContentDrawer({ item, onClose }: { item: ContentItem | null; onClose: () => void }) {
  const score = item?.quality ? (item.quality.score <= 1 ? Math.round(item.quality.score * 100) : Math.round(item.quality.score)) : null;
  return (
    <Drawer open={!!item} onClose={onClose} width="w-[720px]" title={item?.title ?? ""}
      footer={item ? <Link href={`/content/${item.id}`} className="inline-flex items-center gap-1 text-[13px] font-medium text-accent hover:underline">Open to review, edit and publish <ExternalLink className="size-3.5" /></Link> : null}>
      {item ? (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-3 text-[12.5px] text-ink-2">
            <StatusPill status={item.status} label={item.status === "draft" ? "Needs approval" : undefined} />
            {score !== null ? <span>SEO / quality score <b className={score >= 85 ? "text-ok" : score >= 70 ? "text-ink" : "text-warn"}>{score}</b>/100</span> : null}
            <span>Created {dateTime(item.created_at)}</span>
            {item.published_at ? <span>Published {dateTime(item.published_at)}</span> : null}
          </div>
          {item.publications.length ? (
            <p className="text-[12.5px] text-ink-2">
              Published to: {item.publications.map((p) => `${(p as { connection_name?: string }).connection_name ?? "site"} (${(p as { status?: string }).status ?? "sent"})`).join(", ")}
            </p>
          ) : null}
          {item.seo?.title_tag || item.seo?.meta_description ? (
            <div className="rounded-lg border border-line bg-surface-2/50 p-3 text-[12.5px]">
              <p className="font-medium text-ink">{item.seo?.title_tag}</p>
              <p className="mt-1 text-ink-2">{item.seo?.meta_description}</p>
              {item.seo?.keywords?.length ? <p className="mt-1 text-muted">Keywords: {item.seo.keywords.join(", ")}</p> : null}
            </div>
          ) : null}
          {item.quality?.flags?.length ? <p className="text-[12.5px] text-warn">Flags: {item.quality.flags.join(", ")}</p> : null}
          {item.image_url ? /* eslint-disable-next-line @next/next/no-img-element */ <img src={item.image_url} alt="" className="max-h-56 rounded-lg border border-line object-cover" /> : null}
          <Markdown text={bodyOf(item) || item.summary || "No body yet."} />
        </div>
      ) : null}
    </Drawer>
  );
}
