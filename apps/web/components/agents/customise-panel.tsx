"use client";

// Customise one agent for this workspace: rules + harness settings (validated, versioned), model, prompts
// (versioned per workspace) and the version history with one-click restore.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { History, RotateCcw, Save } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { ConfigForm, missingRequired } from "@/components/platform/config-form";
import { usePermissions } from "@/components/platform/kit";
import { Badge, Banner, Button, Card, CardHeader, Field, Input, Select, Skeleton, Textarea, cn } from "@/components/ui";
import { get, patch, post, put } from "@/lib/api";
import type { AgentDetail } from "@/lib/aentazo-types";
import { ago, dateTime } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import type { AgentVersion, ManagedAgent } from "@/lib/platform-ops-types";

interface PromptVersionRow {
  id: string;
  version: string;
  body: string;
  note: string | null;
  source: "db" | "file";
  active: boolean;
  created_at: string | null;
  created_by: string | null;
}

interface PromptDetail {
  key: string;
  active: { version: string; body: string; source: string; id: string };
  versions: PromptVersionRow[];
}

function PromptEditor({ promptKey, canEdit, reason }: { promptKey: string; canEdit: boolean; reason: string | null }) {
  const q = useQuery({ queryKey: ["prompt", promptKey], queryFn: () => get<PromptDetail>(`/settings/prompts/${promptKey}`) });
  const [body, setBody] = useState("");
  const [note, setNote] = useState("");
  const [open, setOpen] = useState(false);
  const activeId = q.data?.active.id;
  useEffect(() => {
    if (q.data) setBody(q.data.active.body);
  }, [q.data, activeId]);
  const save = useAction(() => put<PromptDetail>(`/settings/prompts/${promptKey}`, { body, note: note || undefined }), {
    success: (r) => `Prompt saved as v${r.active.version}`,
    invalidate: [["prompt", promptKey]],
    onSuccess: () => setNote(""),
  });
  const activate = useAction((versionId: string) => post<PromptDetail>(`/settings/prompts/${promptKey}/activate`, { version_id: versionId }), {
    success: "Prompt version activated",
    invalidate: [["prompt", promptKey]],
  });
  const label = promptKey.replace(/^agents\//, "").replace(/_/g, " ");
  if (q.isPending) return <Skeleton className="h-24" />;
  if (q.isError || !q.data) return <p className="text-[12.5px] text-muted">The prompt “{label}” could not be loaded.</p>;
  const dirty = body.trim() !== q.data.active.body.trim();
  return (
    <div className="rounded-xl border border-line">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="flex w-full items-center justify-between gap-3 px-3.5 py-2.5 text-left transition-colors hover:bg-surface-2"
        aria-expanded={open}
      >
        <span className="min-w-0">
          <span className="block truncate text-[13px] font-medium text-ink capitalize">{label}</span>
          <span className="block font-mono text-[11px] text-muted">{promptKey}</span>
        </span>
        <span className="flex shrink-0 items-center gap-1.5">
          <Badge tone={q.data.active.source === "db" ? "accent" : "neutral"}>v{q.data.active.version}</Badge>
          <span className="text-[11.5px] text-muted">{q.data.active.source === "db" ? "edited here" : "default"}</span>
        </span>
      </button>
      {open ? (
        <div className="space-y-3 border-t border-line p-3.5">
          <Textarea rows={10} value={body} onChange={(e) => setBody(e.target.value)} disabled={!canEdit} className="font-mono text-[12px]" />
          <div className="flex flex-wrap items-end gap-2">
            <Field label="What changed (optional)" className="min-w-[200px] flex-1">
              <Input value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. Friendlier tone for parents" />
            </Field>
            <Button
              variant="primary"
              icon={<Save className="size-3.5" />}
              loading={save.isPending}
              disabledReason={!canEdit ? reason ?? "Only owners can edit prompts" : !dirty ? "No changes" : body.trim().length < 20 ? "At least 20 characters" : null}
              onClick={() => save.mutate(undefined)}
            >
              Save as new version
            </Button>
          </div>
          <div>
            <p className="mb-1.5 text-[11.5px] font-semibold tracking-wide text-muted uppercase">Versions</p>
            <ul className="divide-y divide-line rounded-lg border border-line">
              {q.data.versions.map((v) => (
                <li key={v.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-[12.5px]">
                  <span className="min-w-0">
                    <span className="font-medium text-ink">v{v.version}</span>
                    <span className="ml-2 text-muted">{v.source === "file" ? "Default from the repository" : v.note || "Edited"}</span>
                    {v.created_at ? <span className="ml-2 text-muted">· {ago(v.created_at)}</span> : null}
                  </span>
                  {v.active ? (
                    <Badge tone="ok">Active</Badge>
                  ) : (
                    <Button size="xs" variant="ghost" loading={activate.isPending && activate.variables === v.id} disabledReason={!canEdit ? reason : null} onClick={() => activate.mutate(v.id)}>
                      Use this version
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          </div>
        </div>
      ) : null}
    </div>
  );
}

export function CustomisePanel({ detail, teamKey }: { detail: AgentDetail; teamKey: string }) {
  const agent = detail.agent;
  const perms = usePermissions();
  const qc = useQueryClient();
  const [config, setConfig] = useState<Record<string, unknown>>(agent?.config ?? {});
  const [model, setModel] = useState<string>(agent?.model ?? "fast");
  const [note, setNote] = useState("");
  const versionKey = agent ? `${agent.id}:${agent.version}` : "none";
  useEffect(() => {
    if (agent) {
      setConfig(agent.config ?? {});
      setModel(agent.model);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [versionKey]);
  const versions = useQuery({
    queryKey: ["agent-versions", agent?.id ?? "none"],
    queryFn: () => get<{ items: AgentVersion[] }>(`/agents/${agent?.id}/versions`),
    enabled: Boolean(agent),
  });
  const dirty = useMemo(
    () => Boolean(agent) && (JSON.stringify(config) !== JSON.stringify(agent?.config ?? {}) || model !== agent?.model),
    [config, model, agent],
  );
  const invalidate = [["registry", "agents", detail.manifest.key], ["agent-versions", agent?.id ?? "none"], ["teams"], ["agents"]];
  const save = useAction(() => patch<ManagedAgent>(`/agents/${agent?.id}`, { config, model, version_note: note || undefined }), {
    success: (r) => `Saved as version ${r.version}`,
    invalidate,
    onSuccess: () => setNote(""),
  });
  const restore = useAction((v: AgentVersion) => post<ManagedAgent>(`/agents/${agent?.id}/versions/${v.version}/restore`), {
    success: (_r, v) => `Restored version ${v.version}`,
    invalidate,
    onSuccess: (r) => {
      setConfig(r.config);
      setModel(r.model);
      qc.invalidateQueries({ queryKey: ["registry", "agents", detail.manifest.key] });
    },
  });

  if (!agent) {
    return (
      <Banner tone="info" title="Activate the room to customise this agent" action={<Link href={`/teams/${teamKey}`} className="text-[12.5px] font-medium underline">Open the room</Link>}>
        Settings, prompts and versions belong to your workspace&apos;s copy of the agent, which is created when the room is activated.
      </Banner>
    );
  }
  const missing = missingRequired(detail.config_schema, config);
  const manageReason = perms.reason("agents.manage");
  const modelOptions = Array.from(new Set(["fast", "writer", model].filter(Boolean)));
  const tuning = detail.config_schema.filter((f) => f.group === "tuning");
  const rules = detail.config_schema.filter(
    (f) => f.group !== "tuning" && !["substeps_off", "tools_blocked", "max_model_calls", "max_tool_calls", "max_tokens", "max_items"].includes(f.key) && !f.key.startsWith("approve_"),
  );
  const harness = detail.config_schema.filter((f) => !rules.includes(f) && !tuning.includes(f));

  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_360px]">
      <div className="space-y-3.5">
        <Card>
          <CardHeader title="Rules" subtitle="What this agent works with in your workspace. Every save is a new version you can restore." />
          <div className="p-4">
            <ConfigForm schema={rules} value={config} onChange={setConfig} disabled={Boolean(manageReason)} />
          </div>
        </Card>
        {harness.length ? (
          <Card>
            <CardHeader title="Harness settings" subtitle="Which steps run, which tools are blocked, what needs your approval, and the budget per run." />
            <div className="p-4">
              <ConfigForm schema={harness} value={config} onChange={setConfig} disabled={Boolean(manageReason)} />
            </div>
          </Card>
        ) : null}
        {tuning.length ? (
          <Card>
            <CardHeader title="Tuning" subtitle="House rules, which model each kind of step uses, creativity and how much it does in parallel." />
            <div className="p-4">
              <ConfigForm schema={tuning} value={config} onChange={setConfig} disabled={Boolean(manageReason)} />
            </div>
          </Card>
        ) : null}
        <Card>
          <CardHeader title="Prompts" subtitle="The instructions behind each step that uses a model. Edits are versioned for this workspace only." />
          <div className="space-y-2.5 p-4">
            {detail.prompt_keys.length ? (
              detail.prompt_keys.map((k) => <PromptEditor key={k} promptKey={k} canEdit={!perms.reason("workspace.manage")} reason={perms.reason("workspace.manage")} />)
            ) : (
              <p className="text-[12.5px] text-muted">This agent works with rules only — no prompts to edit.</p>
            )}
          </div>
        </Card>
      </div>
      <div className="space-y-4">
        <Card className="lg:sticky lg:top-4">
          <CardHeader title="Save changes" subtitle={`Current version ${agent.version}`} />
          <div className="space-y-3 p-4">
            <Field label="Model" hint="Applies to the steps that use this agent's main model role.">
              <Select value={model} onChange={(e) => setModel(e.target.value)} disabled={Boolean(manageReason)}>
                {modelOptions.map((o) => (
                  <option key={o} value={o}>
                    {o === "fast" ? "Fast role (workspace fast model)" : o === "writer" ? "Writer role (workspace writer model)" : o}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Note for this version (optional)">
              <Input value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. Added Nagpur and Nashik" />
            </Field>
            {missing.length ? <p className="text-[12px] text-warn">Still needed: {missing.join(", ")}</p> : null}
            <Button
              variant="primary"
              size="md"
              className="w-full"
              icon={<Save className="size-3.5" />}
              loading={save.isPending}
              disabledReason={manageReason ?? (!dirty ? "No changes to save" : null)}
              onClick={() => save.mutate(undefined)}
            >
              Save as version {agent.version + 1}
            </Button>
          </div>
        </Card>
        <Card>
          <CardHeader title={<span className="inline-flex items-center gap-1.5"><History className="size-3.5" aria-hidden /> Version history</span>} />
          <div className="p-2">
            {versions.isPending ? <Skeleton className="m-2 h-20" /> : null}
            <ul className="divide-y divide-line">
              {(versions.data?.items ?? []).map((v) => (
                <li key={v.version} className={cn("flex items-center justify-between gap-2 px-2.5 py-2", v.version === agent.version && "bg-surface-2/60")}>
                  <div className="min-w-0">
                    <p className="text-[12.5px] font-medium text-ink">
                      v{v.version} {v.version === agent.version ? <Badge tone="ok" className="ml-1">Current</Badge> : null}
                    </p>
                    <p className="truncate text-[11.5px] text-muted" title={v.note ?? ""}>
                      {v.note || "No note"} · {dateTime(v.created_at, "d MMM, HH:mm")}
                    </p>
                  </div>
                  {v.version !== agent.version ? (
                    <Button
                      size="xs"
                      variant="ghost"
                      icon={<RotateCcw className="size-3" />}
                      loading={restore.isPending && restore.variables?.version === v.version}
                      disabledReason={manageReason}
                      onClick={() => restore.mutate(v)}
                    >
                      Restore
                    </Button>
                  ) : null}
                </li>
              ))}
            </ul>
          </div>
        </Card>
      </div>
    </div>
  );
}
