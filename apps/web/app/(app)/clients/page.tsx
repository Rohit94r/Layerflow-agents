"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Check, Pencil, Plus } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { AgentGlyph, Empty, StatusPill, categoryOf, iconFor } from "@/components/platform/kit";
import { Badge, Button, Dialog, ErrorState, Field, Input, PageHeader, Select, Skeleton, cn } from "@/components/ui";
import { get, patch, post } from "@/lib/api";
import { ago, num } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import type { Plan, PlanKey, WorkspaceAdminFields } from "@/lib/platform-ops-types";
import type { Blueprint, Workspace } from "@/lib/platform-types";
import { INDUSTRIES, industryLabel, useSwitchWorkspace, useWorkspace } from "@/lib/workspace";

type W = Workspace & Partial<WorkspaceAdminFields>;
const SWATCHES = ["#0f766e", "#2563eb", "#c2410c", "#be123c", "#4d7c0f", "#7c3aed", "#0e7490", "#334155"];

function ColorPicker({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      {SWATCHES.map((c) => (
        <button key={c} type="button" onClick={() => onChange(c)} className={cn("flex size-8 items-center justify-center rounded-lg ring-offset-2 ring-offset-surface", value.toLowerCase() === c && "ring-2 ring-ink")} style={{ background: c }} aria-label={`Use ${c}`}>
          {value.toLowerCase() === c ? <Check className="size-3.5 text-white" /> : null}
        </button>
      ))}
      <input type="color" value={value} onChange={(e) => onChange(e.target.value)} className="size-8 cursor-pointer rounded-lg border border-line bg-surface" aria-label="Custom colour" />
      <Input value={value} onChange={(e) => onChange(e.target.value)} className="h-8 w-24 font-mono text-[12px]" aria-label="Hex colour" />
    </div>
  );
}

/* ---------------- New client wizard ---------------- */
function NewClientWizard({ open, onClose }: { open: boolean; onClose: () => void }) {
  const switchTo = useSwitchWorkspace();
  const [step, setStep] = useState(0);
  const [name, setName] = useState("");
  const [industry, setIndustry] = useState("news_media");
  const [blueprint, setBlueprint] = useState<string | null>(null);
  const [color, setColor] = useState(SWATCHES[1]);
  const [domain, setDomain] = useState("");
  const [created, setCreated] = useState<Workspace | null>(null);
  const bps = useQuery({ queryKey: ["blueprints"], queryFn: () => get<{ items: Blueprint[] }>("/blueprints"), enabled: open, staleTime: Infinity });
  useEffect(() => {
    if (open) {
      setStep(0);
      setName("");
      setIndustry("news_media");
      setBlueprint(null);
      setColor(SWATCHES[1]);
      setDomain("");
      setCreated(null);
    }
  }, [open]);
  useEffect(() => {
    // suggest the blueprint that matches the industry
    const match = bps.data?.items.find((b) => b.industry === industry);
    setBlueprint(match?.key ?? null);
  }, [industry, bps.data]);
  const create = useAction(() => post<Workspace>("/workspaces", { name: name.trim(), industry, blueprint, brand_color: color, domain: domain || null }), {
    success: (w) => `${w.name} created`,
    invalidate: [["workspaces"], ["platform-overview"], ["me"]],
    onSuccess: (w) => setCreated(w),
  });
  const steps = ["Name", "Industry", "Package", "Brand"];
  const canNext = step === 0 ? name.trim().length > 1 : true;
  return (
    <Dialog
      open={open}
      onClose={onClose}
      size="lg"
      title={created ? "Client ready" : "New client"}
      description={created ? undefined : `Step ${step + 1} of ${steps.length} · ${steps[step]}`}
      footer={
        created ? (
          <>
            <Button onClick={onClose}>Stay here</Button>
            <Button variant="primary" onClick={() => switchTo(created.slug)}>
              Open {created.name} <ArrowRight className="size-3.5" />
            </Button>
          </>
        ) : (
          <>
            {step > 0 ? (
              <Button variant="ghost" icon={<ArrowLeft className="size-3.5" />} onClick={() => setStep(step - 1)} className="mr-auto">
                Back
              </Button>
            ) : null}
            {step < steps.length - 1 ? (
              <Button variant="primary" disabledReason={canNext ? null : "Enter a name"} onClick={() => setStep(step + 1)}>
                Continue <ArrowRight className="size-3.5" />
              </Button>
            ) : (
              <Button variant="primary" loading={create.isPending} onClick={() => create.mutate(undefined)}>
                Create client
              </Button>
            )}
          </>
        )
      }
    >
      {created ? (
        <div className="py-4 text-center">
          <span className="mx-auto flex size-12 items-center justify-center rounded-2xl text-[18px] font-semibold text-white" style={{ background: created.brand_color }}>
            {created.name.slice(0, 1)}
          </span>
          <p className="mt-3 text-[15px] font-semibold text-ink">{created.name}</p>
          <p className="mt-1 text-[13px] text-ink-2">
            {created.stats.agents} agents · {created.stats.pipelines} workflows ready{created.blueprint ? " from the package" : ""}.
          </p>
        </div>
      ) : (
        <div>
          <div className="mb-6 flex gap-1.5">
            {steps.map((s, i) => (
              <span key={s} className={cn("h-1 flex-1 rounded-full", i <= step ? "bg-accent" : "bg-surface-3")} />
            ))}
          </div>
          {step === 0 ? (
            <Field label="Client name" hint="You can change it later.">
              <Input autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. MarketPulse News" className="h-10" onKeyDown={(e) => e.key === "Enter" && canNext && setStep(1)} />
            </Field>
          ) : null}
          {step === 1 ? (
            <div className="grid gap-2 sm:grid-cols-2">
              {INDUSTRIES.map((i) => (
                <button key={i.value} type="button" onClick={() => setIndustry(i.value)} className={cn("rounded-xl border px-4 py-3 text-left text-[13.5px]", industry === i.value ? "border-accent bg-accent-soft font-medium text-ink" : "border-line text-ink-2 hover:border-line-strong")}>
                  {i.label}
                </button>
              ))}
            </div>
          ) : null}
          {step === 2 ? (
            bps.isPending ? (
              <Skeleton className="h-48" />
            ) : (
              <div className="grid gap-3 sm:grid-cols-2">
                <button type="button" onClick={() => setBlueprint(null)} className={cn("rounded-xl border p-4 text-left", blueprint === null ? "border-accent bg-accent-soft" : "border-line hover:border-line-strong")}>
                  <p className="text-[13.5px] font-semibold text-ink">Start empty</p>
                  <p className="mt-1 text-[12.5px] text-ink-2">Activate agents from the catalogue yourself.</p>
                </button>
                {bps.data?.items.map((b) => {
                  const Icon = iconFor(b.icon);
                  return (
                    <button key={b.key} type="button" onClick={() => setBlueprint(b.key)} className={cn("rounded-xl border p-4 text-left", blueprint === b.key ? "border-accent bg-accent-soft" : "border-line hover:border-line-strong")}>
                      <p className="flex items-center gap-2 text-[13.5px] font-semibold text-ink">
                        <Icon className="size-4 text-muted" /> {b.name}
                      </p>
                      <p className="mt-1 line-clamp-2 text-[12.5px] text-ink-2">{b.tagline}</p>
                      <div className="mt-2 flex -space-x-1">
                        {b.agents.slice(0, 6).map((a) => (
                          <AgentGlyph key={a.name} kind={a.kind} category={categoryOf(a.kind)} size="sm" className="ring-2 ring-surface" />
                        ))}
                      </div>
                    </button>
                  );
                })}
              </div>
            )
          ) : null}
          {step === 3 ? (
            <div className="space-y-5">
              <Field label="Brand colour" hint="Used as the accent colour in this client's workspace.">
                <ColorPicker value={color} onChange={setColor} />
              </Field>
              <Field label="Website domain" hint="Optional">
                <Input value={domain} onChange={(e) => setDomain(e.target.value)} placeholder="example.com" />
              </Field>
              <div className="flex items-center gap-3 rounded-xl border border-line bg-surface-2 p-4">
                <span className="flex size-9 items-center justify-center rounded-lg text-[14px] font-semibold text-white" style={{ background: /^#[0-9a-f]{6}$/i.test(color) ? color : "#334155" }}>
                  {name.slice(0, 1).toUpperCase() || "?"}
                </span>
                <span>
                  <span className="block text-[13.5px] font-semibold text-ink">{name || "New client"}</span>
                  <span className="block text-[12px] text-muted">
                    {industryLabel(industry)}
                    {blueprint ? ` · ${bps.data?.items.find((b) => b.key === blueprint)?.name}` : " · empty"}
                  </span>
                </span>
              </div>
            </div>
          ) : null}
        </div>
      )}
    </Dialog>
  );
}

/* ---------------- Edit client ---------------- */
function EditClient({ w, onClose }: { w: W | null; onClose: () => void }) {
  const qc = useQueryClient();
  const plans = useQuery({ queryKey: ["plans"], queryFn: () => get<{ items: Plan[] }>("/plans"), staleTime: Infinity });
  const [form, setForm] = useState({ name: "", industry: "", brand_color: "", domain: "", plan: "free" as PlanKey, status: "active" as "active" | "suspended" });
  useEffect(() => {
    if (w) setForm({ name: w.name, industry: w.industry, brand_color: w.brand_color, domain: w.domain ?? "", plan: w.plan ?? "free", status: w.status ?? "active" });
  }, [w]);
  const save = useAction(
    async () => {
      if (!w) return null;
      await patch<Workspace>(`/workspaces/${w.slug}`, { name: form.name, industry: form.industry, brand_color: form.brand_color, domain: form.domain || null });
      if (form.plan !== w.plan || form.status !== w.status) await patch<Workspace>(`/workspaces/${w.slug}`, { plan: form.plan, status: form.status });
      return null;
    },
    {
      success: "Client updated",
      invalidate: [["workspaces"], ["platform-overview"]],
      onSuccess: () => {
        void qc.invalidateQueries({ queryKey: ["me"] });
        onClose();
      },
    },
  );
  return (
    <Dialog
      open={!!w}
      onClose={onClose}
      title={`Edit ${w?.name ?? ""}`}
      footer={
        <Button variant="primary" loading={save.isPending} onClick={() => save.mutate(undefined)}>
          Save
        </Button>
      }
    >
      <div className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Name">
            <Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          </Field>
          <Field label="Industry">
            <Select value={form.industry} onChange={(e) => setForm({ ...form, industry: e.target.value })}>
              {INDUSTRIES.map((i) => (
                <option key={i.value} value={i.value}>
                  {i.label}
                </option>
              ))}
            </Select>
          </Field>
        </div>
        <Field label="Domain">
          <Input value={form.domain} onChange={(e) => setForm({ ...form, domain: e.target.value })} />
        </Field>
        <Field label="Brand colour">
          <ColorPicker value={form.brand_color} onChange={(v) => setForm({ ...form, brand_color: v })} />
        </Field>
        <div className="grid gap-4 border-t border-line pt-4 sm:grid-cols-2">
          <Field label="Plan" hint="Payments aren't connected; this sets the limits.">
            <Select value={form.plan} onChange={(e) => setForm({ ...form, plan: e.target.value as PlanKey })}>
              {(plans.data?.items ?? []).map((p) => (
                <option key={p.key} value={p.key}>
                  {p.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Status" hint="Suspended clients can't run anything.">
            <Select value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value as "active" | "suspended" })}>
              <option value="active">Active</option>
              <option value="suspended">Suspended</option>
            </Select>
          </Field>
        </div>
      </div>
    </Dialog>
  );
}

function Clients() {
  const params = useSearchParams();
  const router = useRouter();
  const ws = useWorkspace();
  const switchTo = useSwitchWorkspace();
  const [wizard, setWizard] = useState(false);
  const [editing, setEditing] = useState<W | null>(null);
  const q = useQuery({ queryKey: ["workspaces"], queryFn: () => get<{ items: W[] }>("/workspaces") });
  useEffect(() => {
    if (params.get("new")) {
      setWizard(true);
      router.replace("/clients");
    }
  }, [params, router]);
  return (
    <div className="mx-auto max-w-[1200px]">
      <PageHeader
        title="Clients"
        subtitle="Each client gets its own workspace: agents, workflows, data, connections and brand."
        actions={
          <Button variant="primary" icon={<Plus className="size-3.5" />} onClick={() => setWizard(true)} disabledReason={ws.isPlatformAdmin ? null : "Only platform admins can add clients"}>
            New client
          </Button>
        }
      />
      {q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : null}
      {q.isPending ? (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <Skeleton key={i} className="h-52 rounded-xl" />
          ))}
        </div>
      ) : null}
      {q.data && !q.data.items.length ? <Empty title="No clients yet" action={<Button variant="primary" onClick={() => setWizard(true)}>New client</Button>} /> : null}
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {q.data?.items.map((w) => (
          <div key={w.slug} className={cn("flex flex-col rounded-xl border bg-surface p-5 shadow-sm", w.slug === ws.slug ? "border-accent/40" : "border-line")}>
            <div className="flex items-start gap-3">
              <span className="flex size-10 shrink-0 items-center justify-center rounded-xl text-[15px] font-semibold text-white" style={{ background: w.brand_color }}>
                {w.name.slice(0, 1)}
              </span>
              <div className="min-w-0 flex-1">
                <p className="truncate text-[14.5px] font-semibold text-ink">{w.name}</p>
                <p className="truncate text-[12px] text-muted">
                  {industryLabel(w.industry)}
                  {w.domain ? ` · ${w.domain}` : ""}
                </p>
              </div>
              <div className="flex flex-col items-end gap-1">
                {w.plan ? <Badge tone={w.plan === "free" ? "neutral" : "accent"}>{w.plan}</Badge> : null}
                {w.status === "suspended" ? <StatusPill status="suspended" /> : null}
              </div>
            </div>
            <dl className="mt-4 grid grid-cols-3 gap-2 rounded-lg bg-surface-2/70 px-3 py-2.5 text-center">
              {[
                ["Agents", w.stats.agents],
                ["Runs 24h", w.stats.runs_24h],
                ["Content 7d", w.stats.content_7d],
              ].map(([l, v]) => (
                <div key={l as string}>
                  <dt className="text-[11px] text-muted">{l}</dt>
                  <dd className="text-[15px] font-semibold text-ink tabular">{num(v as number)}</dd>
                </div>
              ))}
            </dl>
            <div className="mt-3 flex flex-wrap gap-1">
              {w.modules.map((m) => (
                <span key={m} className="rounded-md bg-surface-2 px-1.5 py-0.5 text-[11px] text-ink-2 capitalize">
                  {m}
                </span>
              ))}
            </div>
            <div className="mt-4 flex items-center justify-between border-t border-line pt-3">
              <span className="text-[11.5px] text-muted">Created {ago(w.created_at)}</span>
              <div className="flex gap-1.5">
                <Button size="xs" variant="ghost" icon={<Pencil className="size-3" />} onClick={() => setEditing(w)} disabledReason={ws.isPlatformAdmin ? null : "Platform admins only"}>
                  Edit
                </Button>
                <Button size="xs" variant={w.slug === ws.slug ? "subtle" : "secondary"} onClick={() => (w.slug === ws.slug ? router.push("/") : switchTo(w.slug))}>
                  {w.slug === ws.slug ? "Current" : "Open"}
                </Button>
              </div>
            </div>
          </div>
        ))}
      </div>
      <NewClientWizard open={wizard} onClose={() => setWizard(false)} />
      <EditClient w={editing} onClose={() => setEditing(null)} />
    </div>
  );
}

export default function ClientsPage() {
  return (
    <Suspense fallback={null}>
      <Clients />
    </Suspense>
  );
}
