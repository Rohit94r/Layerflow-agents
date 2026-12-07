"use client";

import { Search, CornerDownLeft } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { Kbd, cn } from "./ui";

const PAGES = [
  { label: "Home", href: "/" },
  { label: "Rooms (SEO Room, Lead Room)", href: "/rooms" },
  { label: "Agent catalogue", href: "/catalogue" },
  { label: "My agents", href: "/agents" },
  { label: "Activity", href: "/activity" },
  { label: "Workflows", href: "/pipelines" },
  { label: "Runs", href: "/runs" },
  { label: "Content", href: "/content" },
  { label: "Outreach", href: "/outreach" },
  { label: "Datasets", href: "/datasets" },
  { label: "Assistant", href: "/assistant" },
  { label: "Connections", href: "/connections" },
  { label: "API keys & SDK", href: "/developers" },
  { label: "Webhooks", href: "/webhooks" },
  { label: "Members", href: "/settings/members" },
  { label: "Usage & plan", href: "/settings/usage" },
  { label: "Audit log", href: "/settings/audit" },
  { label: "Workspace settings", href: "/settings/workspace" },
  { label: "Platform overview", href: "/platform" },
  { label: "Clients", href: "/clients" },
  { label: "Platform health", href: "/platform/health" },
];

interface Item {
  key: string;
  label: string;
  hint?: string;
  href: string;
}

export function CommandPalette({ open, onClose }: { open: boolean; onClose: () => void }) {
  const router = useRouter();
  const [q, setQ] = useState("");
  const [idx, setIdx] = useState(0);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (open) {
      setQ("");
      setIdx(0);
      setTimeout(() => input.current?.focus(), 0);
    }
  }, [open]);

  const items = useMemo<Item[]>(
    () => PAGES.filter((p) => !q || p.label.toLowerCase().includes(q.toLowerCase())).map<Item>((p) => ({ key: `p:${p.href}`, label: p.label, href: p.href })),
    [q],
  );

  useEffect(() => setIdx(0), [items.length]);

  if (!open) return null;
  const go = (item: Item | undefined) => {
    if (!item) return;
    onClose();
    router.push(item.href);
  };

  return (
    <div className="fixed inset-0 z-[85] flex items-start justify-center bg-black/40 p-4 pt-[12vh]" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div role="dialog" aria-modal="true" data-open="true" aria-label="Search" className="w-full max-w-xl overflow-hidden rounded-lg border border-line bg-surface shadow-2xl">
        <div className="flex items-center gap-2 border-b border-line px-3">
          <Search className="size-4 text-muted" aria-hidden />
          <input
            ref={input}
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") onClose();
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setIdx((i) => Math.min(items.length - 1, i + 1));
              }
              if (e.key === "ArrowUp") {
                e.preventDefault();
                setIdx((i) => Math.max(0, i - 1));
              }
              if (e.key === "Enter") go(items[idx]);
            }}
            placeholder="Jump to a page"
            className="h-12 flex-1 bg-transparent text-sm text-ink outline-none placeholder:text-muted"
            aria-label="Search query"
          />
          <Kbd>Esc</Kbd>
        </div>
        <ul className="max-h-[50vh] overflow-y-auto py-1" role="listbox">
          {items.length === 0 ? <li className="px-4 py-6 text-center text-sm text-muted">No matching page</li> : null}
          {items.map((item, i) => (
            <li key={item.key} role="option" aria-selected={i === idx}>
              <button
                type="button"
                onMouseEnter={() => setIdx(i)}
                onClick={() => go(item)}
                className={cn("flex w-full items-center gap-2.5 px-4 py-2 text-left text-[13px]", i === idx ? "bg-surface-2 text-ink" : "text-ink-2")}
              >
                <span className="text-muted">
                  <CornerDownLeft className="size-3.5" />
                </span>
                <span className="min-w-0 flex-1 truncate">{item.label}</span>
                {item.hint ? <span className="shrink-0 text-[11px] text-muted">{item.hint}</span> : null}
              </button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
