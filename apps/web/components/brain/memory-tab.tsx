"use client";

// Memory: short notes the agents read before they work. Pending notes (written by an agent or the learning loop
// while approval is required) wait for a human; usage bars show how much of each scope's budget is used.
import { Brain, Check, Pencil, Plus, Trash2, X } from "lucide-react";
import { useMemo, useState } from "react";
import { usePermissions } from "@/components/platform/kit";
import { Badge, Button, Card, CardHeader, EmptyState, Field, Select, SkeletonRows, Textarea, ErrorState, cn, type Tone } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { useAddMemory, useDecideMemory, useMemories, useRemoveMemory, useUpdateMemory } from "@/lib/brain-api";
import { budgetOf, scopeLabel, type Memory } from "@/lib/brain-types";
import { ago } from "@/lib/format";
import { useToast } from "@/lib/toast";
import { useScopeOptions, type ScopeOption } from "./scopes";

const KINDS: { value: string; label: string; hint: string }[] = [
  { value: "fact", label: "Fact", hint: "Something true about the business (service area, products, prices)" },
  { value: "preference", label: "Preference", hint: "How you want things done (tone, words to avoid, approvals)" },
  { value: "lesson", label: "Lesson", hint: "What went wrong before and how to avoid it" },
];
const KIND_TONE: Record<string, Tone> = { fact: "info", preference: "accent", lesson: "warn" };

function ScopeSelect({ value, onChange, options }: { value: string; onChange: (v: string) => void; options: ScopeOption[] }) {
  const groups: ScopeOption["group"][] = ["Workspace", "Rooms", "Agents"];
  return (
    <Select value={value} onChange={(e) => onChange(e.target.value)}>
      {groups.map((g) => {
        const opts = options.filter((o) => o.group === g);
        return opts.length ? (
          <optgroup key={g} label={g}>
            {opts.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </optgroup>
        ) : null;
      })}
    </Select>
  );
}

function UsageBar({ used, budget }: { used: number; budget: number }) {
  const pct = Math.min(100, Math.round((used / budget) * 100));
  const tone = pct >= 100 ? "bg-bad" : pct >= 80 ? "bg-warn" : "bg-ok";
  return (
    <div className="w-40" aria-label={`${used} of ${budget} characters used`}>
      <div className="h-1.5 overflow-hidden rounded bg-surface-3">
        <div className={cn("h-full rounded", tone)} style={{ width: `${pct}%` }} />
      </div>
      <p className="mt-1 text-right text-[11px] text-muted tabular">
        {used} / {budget} chars
      </p>
    </div>
  );
}

function MemoryRow({ m, canEdit, reason }: { m: Memory; canEdit: boolean; reason: string | null }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(m.text);
  const update = useUpdateMemory();
  const remove = useRemoveMemory();
  const decide = useDecideMemory();
  const toast = useToast();
  const pending = m.status === "pending";
  const onError = (title: string) => (e: unknown) => toast.error(title, errorMessage(e));
  return (
    <li className={cn("px-4 py-3", pending && "bg-warn-soft/50")}>
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge tone={KIND_TONE[m.kind] ?? "neutral"}>{m.kind}</Badge>
        {pending ? <Badge tone="warn">Waiting for approval</Badge> : null}
        {m.status === "rejected" ? <Badge tone="bad">Rejected</Badge> : null}
        <span className="text-[11.5px] text-muted">
          {m.source ? `from ${m.source} · ` : ""}
          {ago(m.updated_at ?? m.created_at)}
        </span>
      </div>
      {editing ? (
        <div className="mt-2 space-y-2">
          <Textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} aria-label="Memory text" />
          <div className="flex gap-2">
            <Button
              size="xs"
              variant="primary"
              icon={<Check className="size-3.5" />}
              loading={update.isPending}
              disabled={!text.trim() || text.trim() === m.text}
              onClick={() =>
                update.mutate({ id: m.id, text: text.trim() }, { onSuccess: () => setEditing(false), onError: onError("Could not save the memory") })
              }
            >
              Save
            </Button>
            <Button
              size="xs"
              variant="ghost"
              onClick={() => {
                setText(m.text);
                setEditing(false);
              }}
            >
              Cancel
            </Button>
          </div>
        </div>
      ) : (
        <p className="mt-1.5 text-[13px] leading-relaxed whitespace-pre-wrap text-ink">{m.text}</p>
      )}
      {!editing ? (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {pending ? (
            <>
              <Button
                size="xs"
                variant="primary"
                icon={<Check className="size-3.5" />}
                disabledReason={reason}
                loading={decide.isPending && decide.variables?.approve === true}
                onClick={() => decide.mutate({ id: m.id, approve: true }, { onError: onError("Could not approve") })}
              >
                Approve
              </Button>
              <Button
                size="xs"
                icon={<X className="size-3.5" />}
                disabledReason={reason}
                loading={decide.isPending && decide.variables?.approve === false}
                onClick={() => decide.mutate({ id: m.id, approve: false }, { onError: onError("Could not reject") })}
              >
                Reject
              </Button>
            </>
          ) : null}
          <Button size="xs" variant="ghost" icon={<Pencil className="size-3.5" />} disabled={!canEdit} disabledReason={reason} onClick={() => setEditing(true)}>
            Edit
          </Button>
          <Button
            size="xs"
            variant="ghost"
            icon={<Trash2 className="size-3.5" />}
            disabledReason={reason}
            loading={remove.isPending}
            onClick={() => {
              if (window.confirm("Remove this memory? The agents stop reading it right away.")) {
                remove.mutate(m.id, { onError: onError("Could not remove the memory") });
              }
            }}
          >
            Remove
          </Button>
        </div>
      ) : null}
    </li>
  );
}

function AddMemory({ options, reason }: { options: ScopeOption[]; reason: string | null }) {
  const [scope, setScope] = useState("workspace");
  const [kind, setKind] = useState("fact");
  const [text, setText] = useState("");
  const add = useAddMemory();
  const toast = useToast();
  const kindHint = KINDS.find((k) => k.value === kind)?.hint;
  return (
    <Card>
      <CardHeader title="Teach the agents something" subtitle="Short, specific notes work best. Agents read them before every run and chat." />
      <form
        className="grid gap-3 p-4 md:grid-cols-[200px_160px_minmax(0,1fr)_auto] md:items-end"
        onSubmit={(e) => {
          e.preventDefault();
          if (!text.trim()) return;
          add.mutate(
            { scope, kind, text: text.trim() },
            {
              onSuccess: (m) => {
                setText("");
                toast.success(m.status === "pending" ? "Saved — waiting for approval" : "Saved to memory");
              },
              onError: (e) => toast.error("Could not save the memory", errorMessage(e)),
            },
          );
        }}
      >
        <Field label="For">
          <ScopeSelect value={scope} onChange={setScope} options={options} />
        </Field>
        <Field label="Kind" hint={kindHint}>
          <Select value={kind} onChange={(e) => setKind(e.target.value)}>
            {KINDS.map((k) => (
              <option key={k.value} value={k.value}>
                {k.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Note">
          <Textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} placeholder="e.g. We only serve Pune, Mumbai and Nashik." />
        </Field>
        <Button type="submit" variant="primary" size="md" icon={<Plus className="size-3.5" />} loading={add.isPending} disabled={!text.trim()} disabledReason={reason}>
          Add
        </Button>
      </form>
    </Card>
  );
}

export function MemoryTab() {
  const memories = useMemories();
  const scopes = useScopeOptions();
  const perms = usePermissions();
  const reason = perms.reason("agents.manage");

  const grouped = useMemo(() => {
    const by = new Map<string, Memory[]>();
    for (const m of memories.data ?? []) {
      const list = by.get(m.scope) ?? [];
      list.push(m);
      by.set(m.scope, list);
    }
    const order = (s: string) => (s === "workspace" ? 0 : s.startsWith("room:") ? 1 : 2);
    return [...by.entries()].sort((a, b) => order(a[0]) - order(b[0]) || a[0].localeCompare(b[0]));
  }, [memories.data]);
  const pendingCount = (memories.data ?? []).filter((m) => m.status === "pending").length;

  return (
    <div className="space-y-3.5">
      <AddMemory options={scopes.options} reason={reason} />
      {memories.isPending ? (
        <SkeletonRows rows={5} />
      ) : memories.isError ? (
        <ErrorState error={memories.error} onRetry={() => memories.refetch()} />
      ) : !grouped.length ? (
        <Card>
          <EmptyState
            icon={<Brain aria-hidden />}
            title="Nothing remembered yet"
            body="Notes appear here when you add them, when you tell an agent in chat to remember something, or when the learning loop records a lesson after a run or a rejection."
          />
        </Card>
      ) : (
        <>
          {pendingCount ? (
            <p className="text-[12.5px] text-warn">
              {pendingCount} note{pendingCount === 1 ? " is" : "s are"} waiting for your approval before the agents use {pendingCount === 1 ? "it" : "them"}.
            </p>
          ) : null}
          {grouped.map(([scope, items]) => {
            const used = items.filter((m) => m.status === "active").reduce((n, m) => n + m.text.length, 0);
            const sorted = [...items].sort((a, b) => Number(b.status === "pending") - Number(a.status === "pending"));
            return (
              <Card key={scope}>
                <CardHeader title={scopeLabel(scope, scopes.names)} subtitle={`${items.length} note${items.length === 1 ? "" : "s"}`} actions={<UsageBar used={used} budget={budgetOf(scope)} />} />
                <ul className="divide-y divide-line">
                  {sorted.map((m) => (
                    <MemoryRow key={m.id} m={m} canEdit={!reason} reason={reason} />
                  ))}
                </ul>
              </Card>
            );
          })}
        </>
      )}
    </div>
  );
}
