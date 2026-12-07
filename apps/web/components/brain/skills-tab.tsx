"use client";

// Skills: reusable procedures (markdown) the agents follow, attached to some agents or to all of them. Every save is
// a version you can restore; skills written by an agent wait for approval when that is required.
import { BookOpen, Check, History, Plus, RotateCcw, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Markdown, usePermissions } from "@/components/platform/kit";
import { Badge, Button, Card, Checkbox, Dialog, Drawer, EmptyState, ErrorState, Field, Input, SkeletonRows, Textarea, td, th } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { useApproveSkill, useCreateSkill, useDeleteSkill, useRestoreSkill, useSkillVersions, useSkills, useUpdateSkill } from "@/lib/brain-api";
import type { Skill } from "@/lib/brain-types";
import { ago } from "@/lib/format";
import { useToast } from "@/lib/toast";
import { useScopeOptions, type AgentOption } from "./scopes";

const SLUG = /^[a-z0-9][a-z0-9-]{1,48}$/;
const slugify = (s: string) =>
  s
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 48);

function AgentPicker({ agents, value, onChange }: { agents: AgentOption[]; value: string[]; onChange: (v: string[]) => void }) {
  if (!agents.length) return <p className="text-[12px] text-muted">No agents yet: activate a room first. An unattached skill is available to every agent.</p>;
  return (
    <div className="grid max-h-48 gap-1.5 overflow-y-auto rounded-lg border border-line p-2.5 sm:grid-cols-2">
      {agents.map((a) => (
        <label key={a.key} className="flex items-center gap-2 text-[12.5px] text-ink">
          <Checkbox
            checked={value.includes(a.key)}
            onChange={(on) => onChange(on ? [...value, a.key] : value.filter((k) => k !== a.key))}
            label={a.name}
          />
          <span className="truncate">{a.name}</span>
          <span className="truncate text-[11px] text-muted">{a.room}</span>
        </label>
      ))}
    </div>
  );
}

function statusTone(status: string) {
  return status === "active" ? "ok" : status === "pending" ? "warn" : "neutral";
}

function NewSkillDialog({ open, onClose, agents }: { open: boolean; onClose: () => void; agents: AgentOption[] }) {
  const [title, setTitle] = useState("");
  const [name, setName] = useState("");
  const [nameTouched, setNameTouched] = useState(false);
  const [description, setDescription] = useState("");
  const [body, setBody] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const create = useCreateSkill();
  const toast = useToast();
  const slug = nameTouched ? name : slugify(title);
  const valid = SLUG.test(slug) && title.trim() && description.trim() && body.trim();

  useEffect(() => {
    if (!open) {
      setTitle("");
      setName("");
      setNameTouched(false);
      setDescription("");
      setBody("");
      setPicked([]);
    }
  }, [open]);

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="New skill"
      description="A procedure the agents follow step by step. Keep it concrete: when to use it, the steps, and what good output looks like."
      size="lg"
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            variant="primary"
            loading={create.isPending}
            disabled={!valid}
            onClick={() =>
              create.mutate(
                { name: slug, title: title.trim(), description: description.trim(), body, agents: picked },
                {
                  onSuccess: (s) => {
                    toast.success(s.status === "pending" ? "Skill saved — waiting for approval" : "Skill saved");
                    onClose();
                  },
                  onError: (e) => toast.error("Could not save the skill", errorMessage(e)),
                },
              )
            }
          >
            Save skill
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Title">
            <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Write a city fees page" />
          </Field>
          <Field label="Name" hint={`Use it in chat as /${slug || "name"}`} error={slug && !SLUG.test(slug) ? "Lowercase letters, digits and dashes" : undefined}>
            <Input
              value={slug}
              onChange={(e) => {
                setNameTouched(true);
                setName(e.target.value.toLowerCase());
              }}
              className="font-mono"
            />
          </Field>
        </div>
        <Field label="When to use it">
          <Input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="When a page about fees for one city and course is planned" />
        </Field>
        <Field label="Procedure (markdown)">
          <Textarea rows={10} value={body} onChange={(e) => setBody(e.target.value)} className="font-mono text-[12.5px]" placeholder={"1. …\n2. …\n3. …"} />
        </Field>
        <Field label="Attach to agents" hint="None selected = available to every agent.">
          <AgentPicker agents={agents} value={picked} onChange={setPicked} />
        </Field>
      </div>
    </Dialog>
  );
}

function SkillDrawer({ skill, onClose, agents, reason }: { skill: Skill | null; onClose: () => void; agents: AgentOption[]; reason: string | null }) {
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [body, setBody] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [note, setNote] = useState("");
  const [preview, setPreview] = useState(false);
  const update = useUpdateSkill();
  const restore = useRestoreSkill();
  const approve = useApproveSkill();
  const remove = useDeleteSkill();
  const versions = useSkillVersions(skill?.id ?? null);
  const toast = useToast();

  useEffect(() => {
    if (skill) {
      setTitle(skill.title);
      setDescription(skill.description);
      setBody(skill.body);
      setPicked(skill.agents ?? []);
      setNote("");
      setPreview(false);
    }
  }, [skill]);

  if (!skill) return null;
  const dirty =
    title !== skill.title || description !== skill.description || body !== skill.body || picked.join(",") !== (skill.agents ?? []).join(",");
  const onError = (t: string) => (e: unknown) => toast.error(t, errorMessage(e));

  return (
    <Drawer
      open
      onClose={onClose}
      width="w-[640px]"
      title={
        <span className="flex flex-wrap items-center gap-2">
          {skill.title}
          <Badge>v{skill.version}</Badge>
          <Badge tone={statusTone(skill.status)}>{skill.status}</Badge>
        </span>
      }
      footer={
        <>
          <Button
            variant="ghost"
            icon={<Trash2 className="size-3.5" />}
            disabledReason={reason}
            loading={remove.isPending}
            onClick={() => {
              if (window.confirm(`Delete the skill "${skill.title}"? Agents stop using it right away.`)) {
                remove.mutate(skill.id, { onSuccess: onClose, onError: onError("Could not delete the skill") });
              }
            }}
          >
            Delete
          </Button>
          {skill.status === "pending" ? (
            <Button
              icon={<Check className="size-3.5" />}
              disabledReason={reason}
              loading={approve.isPending}
              onClick={() => approve.mutate(skill.id, { onSuccess: () => toast.success("Skill approved"), onError: onError("Could not approve") })}
            >
              Approve
            </Button>
          ) : null}
          <Button
            variant="primary"
            disabled={!dirty || !body.trim()}
            disabledReason={reason}
            loading={update.isPending}
            onClick={() =>
              update.mutate(
                { id: skill.id, title: title.trim(), description: description.trim(), body, agents: picked, note: note.trim() || undefined },
                { onSuccess: () => toast.success("Saved as a new version"), onError: onError("Could not save the skill") },
              )
            }
          >
            Save new version
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <p className="font-mono text-[12px] text-muted">/{skill.name}</p>
        <Field label="Title">
          <Input value={title} onChange={(e) => setTitle(e.target.value)} />
        </Field>
        <Field label="When to use it">
          <Input value={description} onChange={(e) => setDescription(e.target.value)} />
        </Field>
        <div>
          <div className="mb-1 flex items-center justify-between">
            <span className="text-xs font-medium text-ink-2">Procedure</span>
            <button type="button" className="text-[12px] font-medium text-ink-2 underline hover:text-ink" onClick={() => setPreview((v) => !v)}>
              {preview ? "Edit" : "Preview"}
            </button>
          </div>
          {preview ? (
            <div className="rounded-lg border border-line p-3">
              <Markdown text={body} className="text-[13px]" />
            </div>
          ) : (
            <Textarea rows={12} value={body} onChange={(e) => setBody(e.target.value)} className="font-mono text-[12.5px]" aria-label="Procedure" />
          )}
        </div>
        <Field label="Attached to" hint="None selected = available to every agent.">
          <AgentPicker agents={agents} value={picked} onChange={setPicked} />
        </Field>
        <Field label="Change note (optional)">
          <Input value={note} onChange={(e) => setNote(e.target.value)} placeholder="What changed and why" />
        </Field>

        <div>
          <p className="mb-2 flex items-center gap-1.5 text-xs font-medium text-ink-2">
            <History className="size-3.5" aria-hidden /> Version history
          </p>
          {versions.isPending ? (
            <SkeletonRows rows={3} />
          ) : versions.isError ? (
            <p className="text-[12px] text-bad">{errorMessage(versions.error)}</p>
          ) : (
            <ul className="divide-y divide-line rounded-lg border border-line">
              {(versions.data ?? []).map((v) => (
                <li key={v.version} className="flex items-center justify-between gap-3 px-3 py-2 text-[12.5px]">
                  <div className="min-w-0">
                    <span className="font-medium text-ink">v{v.version}</span>
                    <span className="ml-2 text-muted">
                      {ago(v.created_at)}
                      {v.created_by ? ` · ${v.created_by}` : ""}
                    </span>
                    {v.note ? <p className="truncate text-ink-2">{v.note}</p> : null}
                  </div>
                  {v.version !== skill.version ? (
                    <Button
                      size="xs"
                      variant="ghost"
                      icon={<RotateCcw className="size-3.5" />}
                      disabledReason={reason}
                      loading={restore.isPending && restore.variables?.version === v.version}
                      onClick={() =>
                        restore.mutate(
                          { id: skill.id, version: v.version },
                          { onSuccess: () => toast.success(`Restored v${v.version} as a new version`), onError: onError("Could not restore") },
                        )
                      }
                    >
                      Restore
                    </Button>
                  ) : (
                    <Badge tone="accent">current</Badge>
                  )}
                </li>
              ))}
              {!versions.data?.length ? <li className="px-3 py-2 text-[12px] text-muted">No earlier versions.</li> : null}
            </ul>
          )}
        </div>
      </div>
    </Drawer>
  );
}

export function SkillsTab() {
  const skills = useSkills();
  const scopes = useScopeOptions();
  const perms = usePermissions();
  const reason = perms.reason("agents.manage");
  const [creating, setCreating] = useState(false);
  const [openId, setOpenId] = useState<string | null>(null);
  const open = skills.data?.find((s) => s.id === openId) ?? null;
  const agentName = (key: string) => scopes.agents.find((a) => a.key === key)?.name ?? key;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-2xl text-[13px] text-ink-2">
          Skills are procedures the agents follow. Agents can also propose new skills after a complex task; those wait here for your approval when approval is on.
        </p>
        <Button variant="primary" icon={<Plus className="size-3.5" />} disabledReason={reason} onClick={() => setCreating(true)}>
          New skill
        </Button>
      </div>
      {skills.isPending ? (
        <SkeletonRows rows={5} />
      ) : skills.isError ? (
        <ErrorState error={skills.error} onRetry={() => skills.refetch()} />
      ) : !skills.data.length ? (
        <Card>
          <EmptyState
            icon={<BookOpen aria-hidden />}
            title="No skills yet"
            body="Write the first one (for example how you want a city fees page structured), or let the agents propose skills as they learn."
          />
        </Card>
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full text-[13px]">
            <thead className="border-b border-line">
              <tr>
                <th className={th}>Skill</th>
                <th className={th}>Version</th>
                <th className={th}>Status</th>
                <th className={th}>Agents</th>
                <th className={th}>Used</th>
                <th className={th}>Updated</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {skills.data.map((s) => (
                <tr key={s.id} className="cursor-pointer hover:bg-surface-2" onClick={() => setOpenId(s.id)}>
                  <td className={td}>
                    <p className="font-medium text-ink">{s.title}</p>
                    <p className="text-[12px] text-muted">
                      <span className="font-mono">/{s.name}</span> · {s.description}
                    </p>
                  </td>
                  <td className={td}>v{s.version}</td>
                  <td className={td}>
                    <Badge tone={statusTone(s.status)}>{s.status}</Badge>
                  </td>
                  <td className={td}>
                    {s.agents?.length ? (
                      <div className="flex flex-wrap gap-1">
                        {s.agents.map((k) => (
                          <Badge key={k}>{agentName(k)}</Badge>
                        ))}
                      </div>
                    ) : (
                      <span className="text-[12px] text-muted">All agents</span>
                    )}
                  </td>
                  <td className={td}>{s.uses ?? 0}</td>
                  <td className={td}>
                    <span className="text-[12px] text-muted">{ago(s.updated_at ?? s.created_at)}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
      <NewSkillDialog open={creating} onClose={() => setCreating(false)} agents={scopes.agents} />
      <SkillDrawer skill={open} onClose={() => setOpenId(null)} agents={scopes.agents} reason={reason} />
    </div>
  );
}
