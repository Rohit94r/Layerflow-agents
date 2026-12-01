"use client";

// What the agent actually did to answer: thought → tool → result, one row per step, collapsed by default.
import { ChevronDown, ChevronRight, CircleCheck, CircleX, Lightbulb, Wrench } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { cn } from "@/components/ui";
import type { ChatAction, ChatStep } from "@/lib/brain-types";

function argsPreview(args: Record<string, unknown> | null | undefined): string {
  if (!args) return "";
  const parts = Object.entries(args)
    .filter(([, v]) => v !== null && v !== undefined && v !== "")
    .slice(0, 4)
    .map(([k, v]) => `${k}: ${typeof v === "string" ? v : JSON.stringify(v)}`);
  const text = parts.join(" · ");
  return text.length > 160 ? `${text.slice(0, 157)}…` : text;
}

export function StepList({ steps, defaultOpen = false }: { steps: ChatStep[]; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  if (!steps.length) return null;
  const failed = steps.filter((s) => s.ok === false).length;
  return (
    <div className="mt-2">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="inline-flex items-center gap-1 rounded-md px-1 py-0.5 text-[11.5px] font-medium text-muted hover:bg-surface-2 hover:text-ink"
      >
        {open ? <ChevronDown className="size-3.5" aria-hidden /> : <ChevronRight className="size-3.5" aria-hidden />}
        {steps.length} step{steps.length === 1 ? "" : "s"}
        {failed ? <span className="text-bad">· {failed} failed</span> : null}
      </button>
      {open ? (
        <ol className="mt-1.5 space-y-1.5 border-l border-line pl-3">
          {steps.map((s, i) => (
            <li key={i} className="text-[12px] leading-relaxed">
              {s.thought ? (
                <p className="flex gap-1.5 text-ink-2">
                  <Lightbulb className="mt-0.5 size-3.5 shrink-0 text-muted" aria-hidden />
                  <span>{s.thought}</span>
                </p>
              ) : null}
              {s.tool ? (
                <p className="mt-0.5 flex gap-1.5 text-ink-2">
                  <Wrench className="mt-0.5 size-3.5 shrink-0 text-muted" aria-hidden />
                  <span className="min-w-0">
                    <span className="font-mono text-[11.5px] text-ink">{s.tool}</span>
                    {argsPreview(s.args) ? <span className="ml-1.5 break-words text-muted">{argsPreview(s.args)}</span> : null}
                  </span>
                </p>
              ) : null}
              {s.result_summary || s.ok !== null ? (
                <p className={cn("mt-0.5 flex gap-1.5", s.ok === false ? "text-bad" : "text-ink-2")}>
                  {s.ok === false ? (
                    <CircleX className="mt-0.5 size-3.5 shrink-0" aria-label="failed" />
                  ) : (
                    <CircleCheck className="mt-0.5 size-3.5 shrink-0 text-ok" aria-label="done" />
                  )}
                  <span className="break-words">{s.result_summary || (s.ok === false ? "Failed" : "Done")}</span>
                </p>
              ) : null}
            </li>
          ))}
        </ol>
      ) : null}
    </div>
  );
}

export function ActionChips({ actions }: { actions: ChatAction[] }) {
  if (!actions.length) return null;
  return (
    <div className="mt-2 flex flex-wrap gap-1.5">
      {actions.map((a, i) =>
        a.link ? (
          <Link
            key={i}
            href={a.link}
            className="inline-flex items-center gap-1 rounded-md border border-line bg-surface-2 px-2 py-1 text-[11.5px] font-medium text-ink hover:border-line-strong"
          >
            {a.label} <span aria-hidden>→</span>
          </Link>
        ) : (
          <span key={i} className="inline-flex items-center rounded-md border border-line bg-surface-2 px-2 py-1 text-[11.5px] text-ink-2">
            {a.label}
          </span>
        ),
      )}
    </div>
  );
}
