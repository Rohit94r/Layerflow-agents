"use client";

import { FileText, Folder, Table2 } from "lucide-react";
import { Suspense, useMemo, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { cn, PageHeader, QueryView, Skeleton } from "@/components/ui";
import { Empty, StatusPill } from "@/components/platform/kit";
import type { ContentItem, DatasetField } from "@/lib/platform-types";
import { useContentRooms, useDatasetRows, useRoomContent, type ContentRoom, type RoomTableMeta } from "@/components/content/api";
import { ContentDrawer, RecordDrawer } from "@/components/content/detail";
import { Sheet, type SheetColumn, type SheetRow } from "@/components/content/sheet";

const CONTENT_TABLE = "__content";

export default function ContentPage() {
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full" />}>
      <ContentRooms />
    </Suspense>
  );
}

function ContentRooms() {
  const rooms = useContentRooms();
  return (
    <div className="w-full max-w-none">
      <PageHeader title="Content" subtitle="Everything each room produced, in simple tables. Search, sort, filter and export." />
      <QueryView query={rooms} skeleton={<Skeleton className="h-96 w-full" />} isEmpty={(d) => d.length === 0}
        empty={<Empty icon={<FileText />} title="Nothing here yet" body="Switch a room on and its Autopilot fills these tables with real results." />}>
        {(data) => <Browser rooms={data} />}
      </QueryView>
    </div>
  );
}

function Browser({ rooms }: { rooms: ContentRoom[] }) {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const room = rooms.find((r) => r.key === params.get("room")) ?? rooms.find((r) => r.item_count > 0) ?? rooms[0];
  const tableKey = params.get("table");
  const hasContent = room.content_count > 0 || room.key === "content";
  const tables: { key: string; name: string; count: number; meta?: RoomTableMeta }[] = [
    ...(hasContent ? [{ key: CONTENT_TABLE, name: "Posts & content", count: room.content_count }] : []),
    ...room.tables.map((t) => ({ key: t.id, name: t.name, count: t.count, meta: t })),
  ];
  const current = tables.find((t) => t.key === tableKey) ?? tables.find((t) => t.count > 0) ?? tables[0];

  const go = (r: string, t?: string) => {
    const next = new URLSearchParams();
    next.set("room", r);
    if (t) next.set("table", t);
    router.replace(`${pathname}?${next.toString()}`, { scroll: false });
  };

  return (
    <div className="grid gap-5 lg:grid-cols-[220px_minmax(0,1fr)]">
      <nav aria-label="Rooms" className="flex gap-1 overflow-x-auto lg:flex-col lg:overflow-visible">
        {rooms.map((r) => (
          <button key={r.key} type="button" onClick={() => go(r.key)} className={cn("flex shrink-0 items-center justify-between gap-3 rounded-lg px-3 py-2 text-left text-[13px] transition-colors", r.key === room.key ? "bg-accent/10 font-semibold text-ink" : "text-ink-2 hover:bg-surface-2")}>
            <span className="flex items-center gap-2">
              <span className="size-2 rounded-full" style={{ background: r.color }} />
              {r.name}
            </span>
            <span className="text-[11.5px] text-muted tabular">{r.item_count.toLocaleString()}</span>
          </button>
        ))}
      </nav>

      <section className="min-w-0">
        {tables.length === 0 ? (
          <Empty icon={<Folder />} title={`${room.name} has no tables yet`} body="Turn on this room's Autopilot and it fills here as it works." />
        ) : (
          <>
            <div className="mb-3 flex flex-wrap gap-1.5">
              {tables.map((t) => (
                <button key={t.key} type="button" onClick={() => go(room.key, t.key)} className={cn("inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[12.5px] transition-colors", t.key === current.key ? "border-accent bg-accent/10 font-semibold text-ink" : "border-line text-ink-2 hover:bg-surface-2")}>
                  {t.key === CONTENT_TABLE ? <FileText className="size-3.5" /> : <Table2 className="size-3.5" />}
                  {t.name}
                  <span className="text-muted tabular">{t.count.toLocaleString()}</span>
                </button>
              ))}
            </div>
            {current.key === CONTENT_TABLE ? <ContentTable key={room.key} room={room} /> : <DatasetTable key={current.key} room={room} table={current.meta!} />}
          </>
        )}
      </section>
    </div>
  );
}

function EmptyTable({ room, what }: { room: ContentRoom; what: string }) {
  return <Empty icon={<Table2 />} title={`No ${what} yet`} body={`The ${room.name} Autopilot fills this table as it runs. Nothing is added by hand and nothing here is sample data.`} />;
}

function Loading() {
  return <Skeleton className="h-96 w-full" />;
}

const colType = (f: DatasetField): SheetColumn["type"] => f.type;

function DatasetTable({ room, table }: { room: ContentRoom; table: RoomTableMeta }) {
  const q = useDatasetRows(table.id, table.count);
  const [open, setOpen] = useState<SheetRow | null>(null);
  const columns = useMemo<SheetColumn[]>(() => {
    const cols: SheetColumn[] = table.fields.map((f) => ({ key: f.key, label: f.label, type: colType(f), unit: f.unit }));
    const known = new Set(cols.map((c) => c.key));
    if (!known.has("source_url")) cols.push({ key: "source_url", label: "Source", type: "url" });
    cols.push({ key: "updated_at", label: "Updated", type: "date" });
    return cols;
  }, [table.fields]);
  const rows = useMemo<SheetRow[]>(() => (q.data ?? []).map((r) => ({ ...r.data, source_url: (r.data as Record<string, unknown>).source_url ?? r.source_url, updated_at: r.updated_at, _id: r.id })), [q.data]);
  return (
    <QueryView query={q} skeleton={<Loading />} isEmpty={(d) => d.length === 0} empty={<EmptyTable room={room} what={table.name.toLowerCase()} />}>
      {() => (
        <>
          {table.description ? <p className="mb-2 text-[12.5px] text-ink-2">{table.description}</p> : null}
          <Sheet name={`${room.key}-${table.slug}`} columns={columns} rows={rows} onRowClick={setOpen} activeId={open?._id} />
          <RecordDrawer row={open} columns={columns} title={String(open?.[table.key_field] ?? table.name)} onClose={() => setOpen(null)} />
        </>
      )}
    </QueryView>
  );
}

const scoreOf = (c: ContentItem) => (c.quality ? (c.quality.score <= 1 ? Math.round(c.quality.score * 100) : Math.round(c.quality.score)) : null);

const CONTENT_COLS: SheetColumn[] = [
  { key: "title", label: "Title", type: "text", width: 320 },
  { key: "status", label: "Status", type: "badge", width: 130, render: (r) => <StatusPill status={String(r.status)} label={r.status === "draft" ? "Needs approval" : undefined} /> },
  { key: "formats", label: "Formats", type: "list", width: 160 },
  { key: "score", label: "SEO score", type: "number", width: 100 },
  { key: "seo_title", label: "SEO title", type: "text", width: 240 },
  { key: "tags", label: "Tags", type: "list", width: 220 },
  { key: "workflow", label: "Workflow", type: "text", width: 200 },
  { key: "source_url", label: "Source", type: "url", width: 220 },
  { key: "created_at", label: "Created", type: "date" },
  { key: "published_at", label: "Published", type: "date" },
];

function ContentTable({ room }: { room: ContentRoom }) {
  const q = useRoomContent(room.key, room.content_count);
  const [open, setOpen] = useState<ContentItem | null>(null);
  const rows = useMemo<SheetRow[]>(
    () => (q.data ?? []).map((c) => ({ _id: c.id, title: c.title, status: c.status, formats: Array.from(new Set(c.variants.map((v) => v.format.replace(/_/g, " ")))), score: scoreOf(c), seo_title: c.seo?.title_tag ?? "", tags: c.tags, workflow: c.pipeline_name ?? "", source_url: c.source_url, created_at: c.created_at, published_at: c.published_at })),
    [q.data],
  );
  return (
    <QueryView query={q} skeleton={<Loading />} isEmpty={(d) => d.length === 0} empty={<EmptyTable room={room} what="posts" />}>
      {(items) => (
        <>
          <Sheet name={`${room.key}-content`} columns={CONTENT_COLS} rows={rows} activeId={open?.id} onRowClick={(r) => setOpen(items.find((c) => c.id === r._id) ?? null)} />
          <ContentDrawer item={open} onClose={() => setOpen(null)} />
        </>
      )}
    </QueryView>
  );
}
