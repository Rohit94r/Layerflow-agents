"use client";

// Nested sub-step rows of a harness run step ("2.1 keyword_expand") and its shared budget, straight from the run
// record (pipeline_runs.steps[].substeps / .budget). Nothing here is simulated: rows show only what the run wrote.
import { Check, CircleDashed, Hand, Loader2, MinusCircle, SkipForward, X } from "lucide-react";
import { cn } from "@/components/ui";
import type { BudgetSnapshot, SubStepRow } from "@/lib/aentazo-types";
import { ms, num } from "@/lib/format";

const STATUS_LABEL: Record<SubStepRow["status"], string> = {
  pending: "waiting",
  running: "working",
  succeeded: "done",
  failed: "failed",
  skipped: "skipped",
  off: "switched off",
  awaiting_approval: "needs approval",
};

function SubIcon({ status }: { status: SubStepRow["status"] }) {
  const base = "flex size-5 shrink-0 items-center justify-center rounded-full";
  switch (status) {
    case "succeeded":
      return (
        <span className={cn(base, "bg-ok text-white")}>
          <Check className="size-3" strokeWidth={3} />
        </span>
      );
    case "failed":
      return (
        <span className={cn(base, "bg-bad text-white")}>
          <X className="size-3" strokeWidth={3} />
        </span>
      );
    case "running":
      return (
        <span className={cn(base, "bg-accent-solid text-accent-ink")}>
          <Loader2 className="size-3 animate-spin" />
        </span>
      );
    case "awaiting_approval":
      return (
        <span className={cn(base, "bg-warn text-white")}>
          <Hand className="size-3" />
        </span>
      );
    case "skipped":
      return (
        <span className={cn(base, "border border-line-strong text-muted")}>
          <SkipForward className="size-2.5" />
        </span>
      );
    case "off":
      return (
        <span className={cn(base, "text-muted")}>
          <MinusCircle className="size-3.5" />
        </span>
      );
    default:
      return (
        <span className={cn(base, "text-muted")}>
          <CircleDashed className="size-3.5" />
        </span>
      );
  }
}

export function SubStepList({ rows, className }: { rows: SubStepRow[]; className?: string }) {
  if (!rows.length) return null;
  return (
    <ol className={cn("divide-y divide-line overflow-hidden rounded-lg border border-line bg-surface", className)} aria-label="Sub-agent steps">
      {rows.map((r) => (
        <li key={r.path} className={cn("flex gap-3 px-3 py-2.5", r.status === "off" && "opacity-55", r.status === "running" && "bg-accent-soft/40")}>
          <span className="w-8 shrink-0 pt-0.5 font-mono text-[11.5px] text-muted tabular">{r.path}</span>
          <SubIcon status={r.status} />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
              <span className="text-[12.5px] font-medium text-ink">{r.name}</span>
              <span className={cn("text-[11.5px]", r.status === "failed" ? "text-bad" : r.status === "awaiting_approval" ? "text-warn" : "text-muted")}>
                {STATUS_LABEL[r.status] ?? r.status}
                {r.attempts > 1 ? ` · ${r.attempts} attempts` : ""}
              </span>
            </div>
            {r.status === "running" && r.doing ? <p className="mt-0.5 text-[12px] text-accent">{r.doing}…</p> : null}
            {r.note ? <p className="mt-0.5 text-[12px] text-ink-2">{r.note}</p> : null}
            {r.error ? <p className="mt-0.5 text-[12px] text-bad">{r.error}</p> : null}
          </div>
          {r.status !== "off" && r.status !== "pending" ? (
            <span className="hidden shrink-0 text-right text-[11.5px] text-ink-2 tabular sm:block">
              {r.items_in} → <strong className="font-semibold text-ink">{r.items_out}</strong>
              <span className="block text-muted">
                {r.tool_calls} tool{r.tool_calls === 1 ? "" : "s"} · {r.model_calls} model{r.tokens ? ` · ${num(r.tokens)} tok` : ""}
                {r.duration_ms !== null ? ` · ${ms(r.duration_ms)}` : ""}
              </span>
            </span>
          ) : null}
        </li>
      ))}
    </ol>
  );
}

function Usage({ label, used, limit }: { label: string; used: number; limit?: number }) {
  const ratio = limit ? Math.min(1, used / Math.max(1, limit)) : 0;
  return (
    <div className="min-w-[120px] flex-1">
      <div className="flex items-baseline justify-between gap-2 text-[11.5px]">
        <span className="text-muted">{label}</span>
        <span className="text-ink-2 tabular">
          {num(used)}
          {limit ? <span className="text-muted"> / {num(limit)}</span> : null}
        </span>
      </div>
      {limit ? (
        <div className="mt-1 h-1 overflow-hidden rounded-full bg-surface-3">
          <div className={cn("h-full rounded-full", ratio >= 1 ? "bg-bad" : ratio >= 0.8 ? "bg-warn" : "bg-accent")} style={{ width: `${ratio * 100}%` }} />
        </div>
      ) : null}
    </div>
  );
}

/** Used vs limits of a team's shared budget (model calls, tokens, tool calls). */
export function BudgetBar({ budget, className }: { budget: BudgetSnapshot; className?: string }) {
  return (
    <div className={cn("flex flex-wrap gap-4 rounded-lg border border-line bg-surface px-3 py-2.5", className)} aria-label="Budget used">
      <Usage label="Model calls" used={budget.used.model_calls} limit={budget.limits.max_model_calls} />
      <Usage label="Tokens" used={budget.used.tokens} limit={budget.limits.max_tokens} />
      <Usage label="Tool calls" used={budget.used.tool_calls} limit={budget.limits.max_tool_calls} />
    </div>
  );
}
