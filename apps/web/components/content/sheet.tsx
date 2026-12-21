"use client";
// Excel-like grid: sticky header, row numbers, sortable + resizable columns, per-column filters, global search,
// virtualised rows (thousands are fine), typed cells, CSV export of the current filtered view.
import { ArrowDown, ArrowUp, Download, ExternalLink } from "lucide-react";
import { useMemo, useRef, useState, type ReactNode } from "react";
import { Button, cn } from "@/components/ui";
import { SearchInput } from "@/components/platform/kit";
import { dateTime } from "@/lib/format";

export type CellType = "text" | "number" | "currency" | "url" | "list" | "rating" | "boolean" | "date" | "badge";
export interface SheetColumn {
  key: string;
  label: string;
  type: CellType;
  unit?: string;
  width?: number;
  render?: (row: SheetRow) => ReactNode;
}
export type SheetRow = Record<string, unknown> & { _id: string };

const ROW_H = 34;
const NUM_W = 52;

const asText = (v: unknown): string => {
  if (v === null || v === undefined) return "";
  if (Array.isArray(v)) return v.map(asText).join(", ");
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
};
const isDateLike = (s: string) => /^\d{4}-\d{2}-\d{2}/.test(s) && !Number.isNaN(Date.parse(s));
const fmtDate = (v: unknown) => {
  const s = asText(v);
  return s && isDateLike(s) ? dateTime(s, s.length > 10 ? "d MMM yyyy, HH:mm" : "d MMM yyyy") : s;
};
const numeric = (t: CellType) => t === "number" || t === "currency" || t === "rating";

export function Cell({ col, value, expanded }: { col: SheetColumn; value: unknown; expanded?: boolean }) {
  if (value === null || value === undefined || value === "" || (Array.isArray(value) && !value.length)) return <span className="text-muted/60">—</span>;
  switch (col.type) {
    case "url": {
      const s = asText(value);
      return /^https?:\/\//i.test(s) ? (
        <a href={s} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()} className="inline-flex max-w-full items-center gap-1 text-accent hover:underline">
          <span className={expanded ? "break-all" : "truncate"}>{s.replace(/^https?:\/\/(www\.)?/, "")}</span>
          <ExternalLink className="size-3 shrink-0" />
        </a>
      ) : (
        <span className={expanded ? "" : "truncate"}>{s}</span>
      );
    }
    case "date":
      return <span className="tabular">{fmtDate(value)}</span>;
    case "number":
    case "rating":
    case "currency": {
      const n = Number(value);
      if (Number.isNaN(n)) return <span className="truncate">{asText(value)}</span>;
      const txt = n.toLocaleString(undefined, { maximumFractionDigits: 2 });
      return <span className="tabular">{col.type === "currency" || col.unit ? (col.unit === "%" ? `${txt}%` : `${col.unit ?? ""}${txt}`) : txt}</span>;
    }
    case "boolean":
      return value === true || value === "true" || value === 1 ? <span className="font-semibold text-ok">✓</span> : <span className="text-muted">✗</span>;
    case "list": {
      const items = Array.isArray(value) ? value : String(value).split(",");
      return (
        <span className={cn("flex gap-1", expanded ? "flex-wrap" : "overflow-hidden")}>
          {items.map((x, i) => (
            <span key={i} className="shrink-0 rounded-full bg-surface-2 px-1.5 py-px text-[11.5px] text-ink-2">
              {asText(x).trim()}
            </span>
          ))}
        </span>
      );
    }
    case "badge":
      return <span className="rounded-full bg-surface-2 px-2 py-px text-[11.5px] font-medium text-ink-2">{asText(value).replace(/_/g, " ")}</span>;
    default: {
      const s = asText(value);
      return <span className={expanded ? "break-words whitespace-pre-wrap" : "truncate"}>{isDateLike(s) && s.length >= 16 ? fmtDate(s) : s}</span>;
    }
  }
}

function csvEscape(s: string) {
  return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

export function downloadCsv(name: string, cols: SheetColumn[], rows: SheetRow[]) {
  const lines = [cols.map((c) => csvEscape(c.label)).join(",")];
  for (const r of rows) lines.push(cols.map((c) => csvEscape(asText(r[c.key]))).join(","));
  const blob = new Blob(["\ufeff" + lines.join("\r\n")], { type: "text/csv;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `${name.replace(/[^a-z0-9]+/gi, "-").toLowerCase() || "export"}.csv`;
  a.click();
  URL.revokeObjectURL(a.href);
}

export function Sheet({ name, columns, rows, onRowClick, activeId, toolbar }: { name: string; columns: SheetColumn[]; rows: SheetRow[]; onRowClick?: (r: SheetRow) => void; activeId?: string | null; toolbar?: ReactNode }) {
  const [search, setSearch] = useState("");
  const [filters, setFilters] = useState<Record<string, string>>({});
  const [sort, setSort] = useState<{ key: string; dir: 1 | -1 } | null>(null);
  const [widths, setWidths] = useState<Record<string, number>>({});
  const [scrollTop, setScrollTop] = useState(0);
  const box = useRef<HTMLDivElement>(null);

  const w = (c: SheetColumn) => widths[c.key] ?? c.width ?? (c.type === "boolean" || c.type === "rating" ? 90 : c.type === "number" || c.type === "currency" ? 110 : c.type === "date" ? 150 : c.type === "list" ? 220 : 200);
  const total = columns.reduce((s, c) => s + w(c), NUM_W);

  const view = useMemo(() => {
    const terms = search.toLowerCase().split(/\s+/).filter(Boolean);
    const active = Object.entries(filters).filter(([, v]) => v.trim());
    let out = rows.filter((r) => {
      if (terms.length) {
        const hay = columns.map((c) => asText(r[c.key])).join(" ").toLowerCase();
        if (!terms.every((t) => hay.includes(t))) return false;
      }
      return active.every(([k, v]) => asText(r[k]).toLowerCase().includes(v.trim().toLowerCase()));
    });
    if (sort) {
      const col = columns.find((c) => c.key === sort.key);
      const num = col ? numeric(col.type) : false;
      out = [...out].sort((a, b) => {
        const x = a[sort.key];
        const y = b[sort.key];
        if ((x ?? "") === "" && (y ?? "") === "") return 0;
        if ((x ?? "") === "") return 1;
        if ((y ?? "") === "") return -1;
        if (num) return (Number(x) - Number(y)) * sort.dir;
        return asText(x).localeCompare(asText(y), undefined, { numeric: true }) * sort.dir;
      });
    }
    return out;
  }, [rows, columns, search, filters, sort]);

  const viewH = 560;
  const start = Math.max(0, Math.floor(scrollTop / ROW_H) - 8);
  const end = Math.min(view.length, Math.ceil((scrollTop + viewH) / ROW_H) + 8);
  const filtered = view.length !== rows.length;

  const startResize = (e: React.MouseEvent, c: SheetColumn) => {
    e.preventDefault();
    e.stopPropagation();
    const x0 = e.clientX;
    const w0 = w(c);
    const move = (ev: MouseEvent) => setWidths((p) => ({ ...p, [c.key]: Math.max(60, w0 + ev.clientX - x0) }));
    const up = () => {
      window.removeEventListener("mousemove", move);
      window.removeEventListener("mouseup", up);
    };
    window.addEventListener("mousemove", move);
    window.addEventListener("mouseup", up);
  };

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <SearchInput value={search} onChange={setSearch} placeholder="Search every column…" className="w-full sm:w-72" />
        <span className="text-[12px] text-muted tabular">
          {filtered ? `${view.length.toLocaleString()} of ${rows.length.toLocaleString()} rows` : `${rows.length.toLocaleString()} rows`}
        </span>
        {Object.values(filters).some(Boolean) || search ? (
          <button type="button" className="text-[12px] text-accent hover:underline" onClick={() => (setFilters({}), setSearch(""))}>
            Clear filters
          </button>
        ) : null}
        <div className="ml-auto flex items-center gap-2">
          {toolbar}
          <Button size="xs" variant="secondary" icon={<Download className="size-3" />} disabled={!view.length} onClick={() => downloadCsv(name, columns, view)}>
            Export CSV{filtered ? " (filtered)" : ""}
          </Button>
        </div>
      </div>

      <div ref={box} onScroll={(e) => setScrollTop(e.currentTarget.scrollTop)} className="overflow-auto rounded-xl border border-line bg-surface shadow-sm" style={{ maxHeight: viewH + 80 }}>
        <div style={{ minWidth: total }} className="text-[12.5px] text-ink">
          <div className="sticky top-0 z-10 bg-surface-2">
            <div className="flex border-b border-line">
              <div style={{ width: NUM_W }} className="sticky left-0 z-10 shrink-0 border-r border-line bg-surface-2 px-2 py-2 text-right text-[11px] text-muted">
                #
              </div>
              {columns.map((c) => (
                <div key={c.key} style={{ width: w(c) }} className="relative shrink-0 border-r border-line/70">
                  <button type="button" onClick={() => setSort((s) => (s?.key !== c.key ? { key: c.key, dir: 1 } : s.dir === 1 ? { key: c.key, dir: -1 } : null))} className={cn("flex w-full items-center gap-1 px-2.5 py-2 text-[11px] font-semibold tracking-wider text-muted uppercase hover:text-ink", numeric(c.type) && "justify-end")}>
                    <span className="truncate">{c.label}</span>
                    {sort?.key === c.key ? sort.dir === 1 ? <ArrowUp className="size-3 shrink-0" /> : <ArrowDown className="size-3 shrink-0" /> : null}
                  </button>
                  <span onMouseDown={(e) => startResize(e, c)} className="absolute top-0 right-0 h-full w-1.5 cursor-col-resize hover:bg-accent/40" />
                </div>
              ))}
            </div>
            <div className="flex border-b border-line bg-surface">
              <div style={{ width: NUM_W }} className="sticky left-0 shrink-0 border-r border-line bg-surface" />
              {columns.map((c) => (
                <div key={c.key} style={{ width: w(c) }} className="shrink-0 border-r border-line/70 px-1.5 py-1">
                  <input value={filters[c.key] ?? ""} onChange={(e) => setFilters((p) => ({ ...p, [c.key]: e.target.value }))} placeholder="filter" aria-label={`Filter ${c.label}`} className="w-full rounded border border-transparent bg-transparent px-1.5 py-0.5 text-[12px] placeholder:text-muted/50 focus:border-line-strong focus:bg-surface-2 focus:outline-none" />
                </div>
              ))}
            </div>
          </div>

          {view.length === 0 ? (
            <p className="px-4 py-10 text-center text-[13px] text-muted">No rows match these filters.</p>
          ) : (
            <div style={{ height: view.length * ROW_H, position: "relative" }}>
              {view.slice(start, end).map((r, i) => {
                const idx = start + i;
                return (
                  <div key={r._id} role="row" onClick={() => onRowClick?.(r)} style={{ position: "absolute", top: idx * ROW_H, height: ROW_H, left: 0, right: 0 }} className={cn("flex items-center border-b border-line/60", onRowClick && "cursor-pointer", activeId === r._id ? "bg-accent/10" : idx % 2 ? "bg-surface-2/30 hover:bg-surface-2" : "hover:bg-surface-2")}>
                    <div style={{ width: NUM_W }} className="sticky left-0 shrink-0 self-stretch border-r border-line bg-inherit px-2 py-2 text-right text-[11px] text-muted tabular">
                      {idx + 1}
                    </div>
                    {columns.map((c) => (
                      <div key={c.key} style={{ width: w(c) }} className={cn("flex min-w-0 shrink-0 items-center overflow-hidden px-2.5", numeric(c.type) && "justify-end")}>
                        {c.render ? c.render(r) : <Cell col={c} value={r[c.key]} />}
                      </div>
                    ))}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
