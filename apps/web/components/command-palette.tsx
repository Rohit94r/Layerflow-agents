"use client";

import { useQuery } from "@tanstack/react-query";
import { Bot, CornerDownLeft, Search, Workflow } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { get } from "@/lib/api";
import type { ManagedAgent } from "@/lib/platform-ops-types";
import type { Pipeline } from "@/lib/platform-types";
import { Kbd, Spinner, cn } from "./ui";

const PAGES = [
  { label: "Home", href: "/" },
  { label: "All rooms", href: "/teams" },
  { label: "SEO Room", href: "/teams/seo" },
  { label: "Lead Room", href: "/teams/leads" },
  { label: "Keyword map", href: "/keyword-map" },
  { label: "Leads", href: "/leads" },
  { label: "Onboard a website", href: "/onboarding" },
  { label: "My agents", href: "/agents" },
  { label: "Activity", href: "/activity" },
  { label: "Workflows", href: "/pipelines" },
  { label: "Runs", href: "/runs" },
  { label: "Content", href: "/content" },
  { label: "Datasets", href: "/datasets" },
  { label: "Assistant", href: "/assistant" },
  { label: "Memory & skills", href: "/brain" },
  { label: "Connections", href: "/connections" },
  { label: "API keys & SDK", href: "/developers" },
  { label: "Webhooks", href: "/webhooks" },
  { label: "Members", href: "/settings/members" },
  { label: "Models", href: "/settings/models" },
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
  icon: "page" | "agent" | "workflow";
}

export function CommandPalette({ open, onClose }: { open: boolean; onClose: () => void }) {
  const router = useRouter();
  const [q, setQ] = useState("");
  const [idx, setIdx] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  // The workspace's agents and workflows, searched in the browser (small lists, cached while the palette is open).
  const agents = useQuery({
    queryKey: ["agents"],
    queryFn: () => get<{ items: ManagedAgent[] }>("/agents"),
    select: (d) => d.items,
    enabled: open,
    staleTime: 30_000,
  });
  const workflows = useQuery({
    queryKey: ["pipelines"],
    queryFn: () => get<{ items: Pipeline[] }>("/pipelines"),
    select: (d) => d.items,
    enabled: open,
    staleTime: 30_000,
  });

  useEffect(() => {
    if (open) {
      setQ("");
      setIdx(0);
      setTimeout(() => input.current?.focus(), 0);
    }
  }, [open]);

  const items = useMemo<Item[]>(() => {
    const needle = q.trim().toLowerCase();
    const match = (s: string) => !needle || s.toLowerCase().includes(needle);
    const pages = PAGES.filter((p) => match(p.label)).map<Item>((p) => ({ key: `p:${p.href}`, label: p.label, href: p.href, icon: "page" }));
    if (!needle) return pages.slice(0, 20);
    const ag = (agents.data ?? [])
      .filter((a) => match(a.name))
      .map<Item>((a) => ({ key: `a:${a.id}`, label: a.name, hint: "agent", href: `/agents/${a.id}`, icon: "agent" }));
    const wf = (workflows.data ?? [])
      .filter((w) => match(w.name))
      .map<Item>((w) => ({ key: `w:${w.id}`, label: w.name, hint: "workflow", href: `/pipelines/${w.id}`, icon: "workflow" }));
    return [...pages, ...ag, ...wf].slice(0, 20);
  }, [q, agents.data, workflows.data]);

  useEffect(() => setIdx(0), [items.length]);

  if (!open) return null;
  const go = (item: Item | undefined) => {
    if (!item) return;
    onClose();
    router.push(item.href);
  };
  const Icon = ({ kind }: { kind: Item["icon"] }) =>
    kind === "agent" ? <Bot className="size-3.5" /> : kind === "workflow" ? <Workflow className="size-3.5" /> : <CornerDownLeft className="size-3.5" />;
  const loading = agents.isFetching || workflows.isFetching;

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
            placeholder="Jump to a page, an agent or a workflow"
            className="h-12 flex-1 bg-transparent text-sm text-ink outline-none placeholder:text-muted"
            aria-label="Search query"
          />
          {loading ? <Spinner /> : <Kbd>Esc</Kbd>}
        </div>
        <ul className="max-h-[50vh] overflow-y-auto py-1" role="listbox">
          {items.length === 0 ? <li className="px-4 py-6 text-center text-sm text-muted">No matches</li> : null}
          {items.map((item, i) => (
            <li key={item.key} role="option" aria-selected={i === idx}>
              <button
                type="button"
                onMouseEnter={() => setIdx(i)}
                onClick={() => go(item)}
                className={cn("flex w-full items-center gap-2.5 px-4 py-2 text-left text-[13px]", i === idx ? "bg-surface-2 text-ink" : "text-ink-2")}
              >
                <span className="text-muted">
                  <Icon kind={item.icon} />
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
