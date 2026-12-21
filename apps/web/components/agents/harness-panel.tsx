"use client";

// "How it works": the harness contract of one primary agent and its sub-agent steps, in plain language plus the
// exact limits (tools, model, budgets, retries, approvals, error policy, contracts, version).
import { Lock, ShieldCheck } from "lucide-react";
import type { ReactNode } from "react";
import { Character } from "@/components/room/character";
import { toolLabel } from "@/components/room/room-state";
import { Badge, Card, CardHeader, cn } from "@/components/ui";
import type { AgentDetail, Manifest, StepSpec } from "@/lib/aentazo-types";

const GROUP_LABEL: Record<string, string> = { collect: "Collect", plan: "Plan", create: "Create", optimise: "Optimise", deliver: "Deliver", lead: "Lead" };
const MODEL_LABEL: Record<string, string> = { fast: "Fast model", writer: "Writer model", embed: "Embeddings", vision: "Vision model", none: "No model (rules only)" };
const EFFECT_LABEL: Record<string, string> = {
  none: "Stays inside Aentazo",
  publish: "Publishes to your site / channels",
  code_patch: "Opens a code pull request",
  crm_push: "Sends to your CRM",
  notify: "Sends notifications",
  outreach: "Sends emails, campaigns or proposals to leads",
};
const ON_ERROR_LABEL: Record<string, string> = { stop: "Stop the team", skip: "Skip and continue", retry: "Retry, then stop" };

function Chips({ items, empty }: { items: string[]; empty: string }) {
  if (!items.length) return <span className="text-[12px] text-muted">{empty}</span>;
  return (
    <div className="flex flex-wrap gap-1.5">
      {items.map((t) => (
        <span key={t} className="inline-flex items-center rounded-md border border-line bg-surface-2 px-1.5 py-0.5 text-[11.5px] text-ink-2" title={t}>
          {toolLabel(t)}
        </span>
      ))}
    </div>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-1 gap-1 py-2 sm:grid-cols-[150px_1fr] sm:gap-4">
      <dt className="text-[12px] font-medium text-muted">{label}</dt>
      <dd className="min-w-0 text-[13px] text-ink">{children}</dd>
    </div>
  );
}

function BudgetLine({ m }: { m: Manifest }) {
  const b = m.budgets;
  return (
    <span className="tabular text-[12.5px] text-ink-2">
      {b.max_model_calls} model calls · {b.max_tokens.toLocaleString("en-IN")} tokens · {b.max_tool_calls} tool calls · {b.max_items} items · {b.timeout_s}s
    </span>
  );
}

function StepCard({ index, spec, m, isLead }: { index: number; spec: StepSpec; m: Manifest; isLead: boolean }) {
  return (
    <li className="rounded-xl border border-line bg-surface p-3.5">
      <div className="flex items-start gap-3">
        <Character state={spec.enabled ? "idle" : "off"} color={m.avatar.color} accessory={m.avatar.accessory} seed={m.key} size={40} label={m.name} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="font-mono text-[11px] text-muted">{index}</span>
            <span className="text-[13.5px] font-semibold text-ink">{isLead ? `${m.name} (lead)` : spec.label ?? m.name}</span>
            <Badge>{GROUP_LABEL[isLead ? "lead" : m.group ?? ""] ?? "Step"}</Badge>
            {spec.locked || isLead ? (
              <Badge tone="info">
                <Lock className="size-3" aria-hidden /> Always on
              </Badge>
            ) : spec.enabled ? (
              <Badge tone="ok">On by default</Badge>
            ) : (
              <Badge>Off by default</Badge>
            )}
            {m.effect !== "none" ? <Badge tone="warn">{EFFECT_LABEL[m.effect]}</Badge> : null}
          </div>
          <p className="mt-1 text-[12.5px] text-ink-2">{m.plain_language}</p>
          <dl className="mt-2 grid gap-x-6 gap-y-1 text-[12px] sm:grid-cols-2">
            <div>
              <dt className="inline text-muted">Model: </dt>
              <dd className="inline text-ink-2">{MODEL_LABEL[m.model] ?? m.model}</dd>
            </div>
            <div>
              <dt className="inline text-muted">If it fails: </dt>
              <dd className="inline text-ink-2">{ON_ERROR_LABEL[spec.on_error ?? m.on_error] ?? m.on_error}</dd>
            </div>
            <div className="sm:col-span-2">
              <dt className="inline text-muted">Budget: </dt>
              <dd className="inline">
                <BudgetLine m={m} />
              </dd>
            </div>
          </dl>
          <div className="mt-2">
            <Chips items={m.tools_allowlist} empty="No tools — pure rules on the items it receives" />
          </div>
        </div>
      </div>
    </li>
  );
}

export function HarnessPanel({ detail }: { detail: AgentDetail }) {
  const m = detail.manifest;
  const allTools = Array.from(new Set([...m.tools_allowlist, ...Object.values(detail.subagents).flatMap((x) => x.tools_allowlist)]));
  const gated = Object.entries(m.approval).filter(([k]) => k !== "audit_only");
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_340px]">
      <div className="space-y-4">
        <Card className="p-4">
          <div className="flex items-start gap-3">
            <ShieldCheck className="mt-0.5 size-5 shrink-0 text-accent" aria-hidden />
            <div className="text-[13px] text-ink-2">
              <p className="font-medium text-ink">Every step runs inside the harness.</p>
              <p className="mt-1">
                Each step can only use the tools listed on it, stops before it would exceed its budget, retries only temporary problems, and
                anything that leaves Aentazo — publishing, CRM pushes, notifications, code changes — waits for your approval unless you switch
                that off. Every tool and model call is recorded in the run log.
              </p>
            </div>
          </div>
        </Card>
        <ol className="space-y-2.5">
          {detail.composition.map((spec, i) => {
            const isLead = spec.use === "@self";
            const sm = isLead ? m : detail.subagents[spec.use];
            if (!sm) return null;
            return <StepCard key={spec.use} index={i + 1} spec={spec} m={sm} isLead={isLead} />;
          })}
        </ol>
      </div>
      <div className="space-y-4">
        <Card>
          <CardHeader title="Harness contract" subtitle={`${m.name} · v${m.version}`} />
          <dl className="divide-y divide-line px-4">
            <Row label="Main model">{MODEL_LABEL[m.model] ?? m.model}</Row>
            <Row label="Team budget">
              <BudgetLine m={m} />
            </Row>
            <Row label="Retries">
              {m.retry.attempts} attempt{m.retry.attempts === 1 ? "" : "s"} · {m.retry.backoff_s}s back-off
              {m.retry.retryable.length ? <span className="block text-[12px] text-muted">On: {m.retry.retryable.join(", ").replace(/_/g, " ")}</span> : null}
            </Row>
            <Row label="On error">{ON_ERROR_LABEL[m.on_error] ?? m.on_error}</Row>
            <Row label="Approvals">
              <ul className="space-y-0.5">
                {gated.map(([effect, on]) => (
                  <li key={effect} className="flex items-center justify-between gap-2 text-[12.5px]">
                    <span className="text-ink-2">{EFFECT_LABEL[effect] ?? effect}</span>
                    <span className={cn("font-medium", on ? "text-warn" : "text-muted")}>{effect === "code_patch" ? "Always asks" : on ? "Asks first" : "Automatic"}</span>
                  </li>
                ))}
              </ul>
            </Row>
            <Row label="Evidence">{m.requires_evidence ? "Every claim must trace to a source" : "Not required"}</Row>
            <Row label="You can change">
              <Chips items={[]} empty={m.client_overridable.length ? m.client_overridable.join(", ").replace(/_/g, " ") : "Nothing (fixed)"} />
            </Row>
            <Row label="Contract">
              <span className="block truncate font-mono text-[11.5px] text-ink-2" title={m.contract ?? ""}>
                {m.contract ?? "—"}
              </span>
            </Row>
          </dl>
        </Card>
        <Card>
          <CardHeader title="All tools this team may use" subtitle="Deny by default: anything not listed is refused and logged." />
          <div className="p-4">
            <Chips items={allTools} empty="No tools" />
          </div>
        </Card>
      </div>
    </div>
  );
}
