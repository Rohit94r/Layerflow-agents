"use client";

import { Download } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui";
import { activeWorkspace, apiUrl } from "@/lib/api";

export function datasetExportUrl(id: string, format: "csv" | "xlsx" | "json") {
  return apiUrl(`/datasets/${id}/export`, { format, workspace: activeWorkspace() ?? undefined });
}

export function ExportMenu({ id, size = "xs" }: { id: string; size?: "xs" | "sm" }) {
  const [open, setOpen] = useState(false);
  return (
    <span className="relative inline-block">
      <Button size={size} variant="secondary" icon={<Download className="size-3" />} onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        Export
      </Button>
      {open ? (
        <span className="absolute right-0 z-20 mt-1 flex w-40 flex-col rounded-lg border border-line bg-surface p-1 shadow-lg" onMouseLeave={() => setOpen(false)}>
          {(
            [
              ["xlsx", "Excel (.xlsx)"],
              ["csv", "CSV"],
              ["json", "JSON"],
            ] as const
          ).map(([f, label]) => (
            <a key={f} href={datasetExportUrl(id, f)} download onClick={() => setOpen(false)} className="rounded-md px-2.5 py-1.5 text-[12.5px] text-ink hover:bg-surface-2">
              {label}
            </a>
          ))}
          <a href={`/datasets/${id}/report?print=1`} onClick={() => setOpen(false)} className="rounded-md px-2.5 py-1.5 text-[12.5px] text-ink hover:bg-surface-2">
            PDF (with pictures)
          </a>
          <a href={`/datasets/${id}/report`} onClick={() => setOpen(false)} className="rounded-md px-2.5 py-1.5 text-[12.5px] text-ink hover:bg-surface-2">
            View as cards
          </a>
        </span>
      ) : null}
    </span>
  );
}

