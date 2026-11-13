"use client";

import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeft,
  Braces,
  CheckCircle2,
  Ghost,
  Hash,
  Linkedin,
  Mail,
  MessageCircle,
  Newspaper,
  Pencil,
  Plug,
  Plus,
  Send,
  Trash2,
  Triangle,
  Twitter,
  Webhook,
  XCircle,
  Zap,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Banner, Button, Card, Dialog, ErrorState, Field, Input, PageHeader, Select, Skeleton, Tabs, Textarea, Toggle, cn } from "@/components/ui";
import { CodeBlock, Empty, Section, StatusPill, usePermissions } from "@/components/platform/kit";
import { del, get, patch, post } from "@/lib/api";
import { ago, dateTime, ms } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import type { ConfigField, Connection, ConnectionKind, ConnectionKindInfo, ConnectionTestResult } from "@/lib/platform-types";

/* ------------------------------------------------------------------ */
/* Icons per connection kind                                            */
/* ------------------------------------------------------------------ */

const KIND_ICONS: Record<string, LucideIcon> = {
  Triangle,
  Newspaper,
  Webhook,
  Linkedin,
  Twitter,
  Send,
  Ghost,
  Hash,
  MessageCircle,
  Mail,
  Braces,
};
const FALLBACK_ICON: Record<ConnectionKind, LucideIcon> = {
  nextjs: Triangle,
  wordpress: Newspaper,
  webhook: Webhook,
  linkedin: Linkedin,
  telegram: Send,
  x: Twitter,
  ghost: Ghost,
  slack: Hash,
  discord: MessageCircle,
  email_smtp: Mail,
  rest_api: Braces,
};

function KindIcon({ kind, icon, size = "md" }: { kind: ConnectionKind; icon?: string; size?: "md" | "lg" }) {
  const Icon = (icon && KIND_ICONS[icon]) || FALLBACK_ICON[kind] || Plug;
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center justify-center border border-line bg-surface-2 text-ink",
        size === "lg" ? "size-10 rounded-xl [&_svg]:size-5" : "size-9 rounded-xl [&_svg]:size-4",
      )}
      aria-hidden
    >
      <Icon />
    </span>
  );
}

/* ------------------------------------------------------------------ */
/* Page                                                                 */
/* ------------------------------------------------------------------ */

type DialogState = { mode: "closed" } | { mode: "create"; kind?: ConnectionKind } | { mode: "edit"; connection: Connection };

export default function ConnectionsPage() {
  const perms = usePermissions();
  const canManage = perms.can("integrations.manage");
  const manageReason = perms.reason("integrations.manage");

  const connections = useQuery({ queryKey: ["connections"], queryFn: () => get<{ items: Connection[] }>("/connections") });
  const kinds = useQuery({ queryKey: ["connection-kinds"], queryFn: () => get<{ items: ConnectionKindInfo[] }>("/connection-kinds"), staleTime: 5 * 60_000 });
  const kindMap = new Map((kinds.data?.items ?? []).map((k) => [k.kind, k]));

  const [dialog, setDialog] = useState<DialogState>({ mode: "closed" });
  const [toDelete, setToDelete] = useState<Connection | null>(null);

  const remove = useAction((c: Connection) => del(`/connections/${c.id}`), {
    success: (_r, c) => `${c.name} removed`,
    invalidate: [["connections"]],
    onSuccess: () => setToDelete(null),
  });

  const items = connections.data?.items ?? [];

  return (
    <div className="mx-auto max-w-[1200px]">
      <PageHeader
        title="Connections"
        subtitle="Where your agents publish and deliver: your website, WordPress, social channels, chat apps and APIs."
        actions={
          <Button variant="primary" size="md" icon={<Plus className="size-4" />} disabledReason={manageReason} onClick={() => setDialog({ mode: "create" })}>
            Add connection
          </Button>
        }
      />

      {connections.isPending ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <Skeleton key={i} className="h-[168px] rounded-xl" />
          ))}
        </div>
      ) : connections.isError ? (
        <Card>
          <ErrorState error={connections.error} onRetry={() => connections.refetch()} />
        </Card>
      ) : items.length === 0 ? (
        <Empty
          icon={<Plug />}
          title="No connections yet"
          body="Connect your website or a channel so agents can publish there. Content always waits for approval when the workflow asks for it."
          action={
            <Button variant="primary" icon={<Plus className="size-3.5" />} disabledReason={manageReason} onClick={() => setDialog({ mode: "create" })}>
              Add your first connection
            </Button>
          }
        />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {items.map((c) => (
            <ConnectionCard
              key={c.id}
              connection={c}
              info={kindMap.get(c.kind)}
              canManage={canManage}
              manageReason={manageReason}
              onEdit={() => setDialog({ mode: "edit", connection: c })}
              onDelete={() => setToDelete(c)}
            />
          ))}
        </div>
      )}

      <ConnectSite onSetup={(kind) => setDialog({ mode: "create", kind })} manageReason={manageReason} />

      {dialog.mode !== "closed" ? (
        <ConnectionDialog
          key={dialog.mode === "edit" ? dialog.connection.id : `new-${dialog.kind ?? ""}`}
          state={dialog}
          kinds={kinds.data?.items ?? []}
          kindsLoading={kinds.isPending}
          onClose={() => setDialog({ mode: "closed" })}
        />
      ) : null}

      <Dialog
        open={Boolean(toDelete)}
        onClose={() => setToDelete(null)}
        size="sm"
        title="Delete connection?"
        description={toDelete ? `${toDelete.name} will be removed and agents that publish to it will skip it.` : undefined}
        footer={
          <>
            <Button onClick={() => setToDelete(null)}>Cancel</Button>
            <Button variant="danger" loading={remove.isPending} onClick={() => toDelete && remove.mutate(toDelete)}>
              Delete
            </Button>
          </>
        }
      >
        <p className="text-[13px] text-ink-2">Stored credentials are deleted too. You can add the connection again at any time.</p>
      </Dialog>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Connection card                                                      */
/* ------------------------------------------------------------------ */

function ConnectionCard({
  connection: c,
  info,
  canManage,
  manageReason,
  onEdit,
  onDelete,
}: {
  connection: Connection;
  info?: ConnectionKindInfo;
  canManage: boolean;
  manageReason: string | null;
  onEdit: () => void;
  onDelete: () => void;
}) {
  const [result, setResult] = useState<ConnectionTestResult | null>(null);
  const test = useAction(() => post<ConnectionTestResult>(`/connections/${c.id}/test`), {
    silent: true,
    invalidate: [["connections"]],
    onSuccess: (r) => setResult(r),
    onError: (e) => setResult({ ok: false, detail: e instanceof Error ? e.message : "Test failed", latency_ms: null }),
  });
  const manual = info && !info.auto_publish;

  return (
    <Card className="flex flex-col p-4">
      <div className="flex items-start gap-3">
        <KindIcon kind={c.kind} icon={info?.icon} />
        <div className="min-w-0 flex-1">
          <p className="truncate text-[14px] font-semibold text-ink">{c.name}</p>
          <p className="truncate text-[12.5px] text-muted">{info?.name ?? c.kind}</p>
        </div>
        <StatusPill status={c.status} />
      </div>

      <div className="mt-3 space-y-1 text-[12.5px] text-ink-2">
        <p title={c.last_used_at ? dateTime(c.last_used_at) : undefined}>Last used {c.last_used_at ? ago(c.last_used_at) : "never"}</p>
        {manual ? <p className="text-muted">Posts are prepared for manual copy.</p> : null}
        {c.last_error ? <p className="line-clamp-2 text-bad">{c.last_error}</p> : null}
      </div>

      {result ? (
        <div className={cn("mt-3 flex items-start gap-2 rounded-lg px-2.5 py-2 text-[12px]", result.ok ? "bg-ok-soft text-ok" : "bg-bad-soft text-bad")} role="status">
          {result.ok ? <CheckCircle2 className="mt-px size-3.5 shrink-0" /> : <XCircle className="mt-px size-3.5 shrink-0" />}
          <span className="min-w-0 break-words">
            {result.detail}
            {result.latency_ms !== null ? <span className="opacity-70"> · {ms(result.latency_ms)}</span> : null}
          </span>
        </div>
      ) : null}

      <div className="mt-auto flex items-center gap-1.5 pt-4">
        <Button icon={<Zap className="size-3.5" />} loading={test.isPending} disabledReason={manageReason} onClick={() => test.mutate(undefined)}>
          Test
        </Button>
        <Button variant="ghost" icon={<Pencil className="size-3.5" />} disabledReason={manageReason} onClick={onEdit}>
          Edit
        </Button>
        <span className="flex-1" />
        <Button variant="ghost" aria-label={`Delete ${c.name}`} title="Delete" disabled={!canManage} disabledReason={manageReason} icon={<Trash2 className="size-3.5" />} onClick={onDelete} />
      </div>
    </Card>
  );
}

/* ------------------------------------------------------------------ */
/* Add / edit dialog                                                    */
/* ------------------------------------------------------------------ */

type Values = Record<string, unknown>;

function initialValues(info: ConnectionKindInfo, existing?: Connection): Values {
  const v: Values = {};
  for (const f of info.fields) {
    if (f.secret) v[f.key] = "";
    else if (existing && existing.config[f.key] !== undefined) v[f.key] = existing.config[f.key];
    else if (f.default !== undefined) v[f.key] = f.default;
    else v[f.key] = f.type === "boolean" ? false : f.type === "string_list" || f.type === "multiselect" ? [] : "";
  }
  return v;
}

function ConnectionDialog({
  state,
  kinds,
  kindsLoading,
  onClose,
}: {
  state: Exclude<DialogState, { mode: "closed" }>;
  kinds: ConnectionKindInfo[];
  kindsLoading: boolean;
  onClose: () => void;
}) {
  const editing = state.mode === "edit" ? state.connection : null;
  const [kind, setKind] = useState<ConnectionKind | null>(editing?.kind ?? (state.mode === "create" ? state.kind ?? null : null));
  const info = kinds.find((k) => k.kind === kind) ?? null;

  const [name, setName] = useState(editing?.name ?? "");
  const [values, setValues] = useState<Values>({});
  const [ready, setReady] = useState<ConnectionKind | null>(null);

  // (Re)initialise the form whenever the chosen kind's schema becomes available.
  useEffect(() => {
    if (info && ready !== info.kind) {
      setValues(initialValues(info, editing ?? undefined));
      if (!editing) setName(info.name);
      setReady(info.kind);
    }
  }, [info, ready, editing]);

  const save = useAction(
    () => {
      if (!info) throw new Error("Pick a connection type");
      const config: Values = {};
      for (const f of info.fields) {
        const v = values[f.key];
        if (f.secret) {
          if (typeof v === "string" && v.trim()) config[f.key] = v.trim();
          continue; // blank secret = keep the stored value
        }
        if (f.type === "number") config[f.key] = v === "" || v === null || v === undefined ? null : Number(v);
        else if (f.type === "string_list") config[f.key] = (Array.isArray(v) ? (v as string[]) : []).map((x) => x.trim()).filter(Boolean);
        else config[f.key] = v;
      }
      return editing ? patch<Connection>(`/connections/${editing.id}`, { name: name.trim(), config }) : post<Connection>("/connections", { name: name.trim() || info.name, kind: info.kind, config });
    },
    {
      success: (c) => (editing ? `${c.name} saved` : `${c.name} connected${c.status === "needs_setup" ? " · finish setup to use it" : ""}`),
      invalidate: [["connections"]],
      onSuccess: onClose,
    },
  );

  const missing = info
    ? info.fields.filter((f) => {
        if (!f.required) return false;
        const v = values[f.key];
        if (f.secret) return !(typeof v === "string" && v.trim()) && !editing?.secrets_set.includes(f.key);
        return v === undefined || v === null || (typeof v === "string" && !v.trim()) || (Array.isArray(v) && !v.some((x) => String(x).trim()));
      })
    : [];

  // Step 1: pick a kind
  if (!info) {
    return (
      <Dialog open onClose={onClose} size="lg" title="Add a connection" description="Pick where your agents should publish or deliver.">
        {kindsLoading ? (
          <div className="grid gap-3 sm:grid-cols-2">
            {Array.from({ length: 6 }).map((_, i) => (
              <Skeleton key={i} className="h-[76px] rounded-xl" />
            ))}
          </div>
        ) : kinds.length === 0 ? (
          <p className="py-6 text-center text-[13px] text-muted">No connection types are available on this server.</p>
        ) : (
          <div className="grid gap-2.5 sm:grid-cols-2">
            {kinds.map((k) => (
              <button
                key={k.kind}
                type="button"
                onClick={() => setKind(k.kind)}
                className="flex items-start gap-3 rounded-xl border border-line bg-surface p-3 text-left transition-colors hover:border-line-strong hover:bg-surface-2 focus-visible:ring-2 focus-visible:ring-accent/30 focus-visible:outline-none"
              >
                <KindIcon kind={k.kind} icon={k.icon} />
                <span className="min-w-0">
                  <span className="flex items-center gap-2 text-[13.5px] font-semibold text-ink">
                    {k.name}
                    {!k.auto_publish ? <span className="rounded bg-surface-2 px-1.5 py-0.5 text-[10.5px] font-medium text-muted">Manual</span> : null}
                  </span>
                  <span className="mt-0.5 line-clamp-2 block text-[12px] text-ink-2">{k.description}</span>
                </span>
              </button>
            ))}
          </div>
        )}
      </Dialog>
    );
  }

  // Step 2: configure
  return (
    <Dialog
      open
      onClose={onClose}
      title={
        <span className="flex items-center gap-2.5">
          {!editing ? (
            <button type="button" onClick={() => setKind(null)} className="rounded p-1 text-muted hover:bg-surface-2 hover:text-ink" aria-label="Back to connection types">
              <ArrowLeft className="size-4" />
            </button>
          ) : null}
          {editing ? `Edit ${editing.name}` : `Connect ${info.name}`}
        </span>
      }
      description={info.description}
      footer={
        <>
          {missing.length ? <span className="mr-auto text-[12px] text-muted">Missing: {missing.map((f) => f.label).join(", ")}. You can save now and finish later.</span> : null}
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={save.isPending} onClick={() => save.mutate(undefined)}>
            {editing ? "Save changes" : "Connect"}
          </Button>
        </>
      }
    >
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate(undefined);
        }}
      >
        {!info.auto_publish ? (
          <Banner tone="info" title="Posts are prepared for manual copy">
            {info.name} doesn&apos;t publish automatically. Agents prepare each post, and you copy it from the content page with one click.
          </Banner>
        ) : null}
        <Field label="Name" hint="Shown in workflows and delivery logs.">
          <Input value={name} onChange={(e) => setName(e.target.value)} placeholder={info.name} />
        </Field>
        {info.fields.map((f) => (
          <ConfigInput key={f.key} field={f} value={values[f.key]} secretSet={Boolean(editing?.secrets_set.includes(f.key))} onChange={(v) => setValues((s) => ({ ...s, [f.key]: v }))} />
        ))}
        {info.docs ? (
          <p className="text-[12px] text-muted">
            Setup guide: <span className="font-mono">{info.docs}</span>
          </p>
        ) : null}
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}

function ConfigInput({ field: f, value, secretSet, onChange }: { field: ConfigField; value: unknown; secretSet: boolean; onChange: (v: unknown) => void }) {
  const label = (
    <>
      {f.label}
      {f.required ? <span className="text-muted"> *</span> : null}
    </>
  );

  if (f.secret) {
    return (
      <Field label={label} hint={secretSet ? "Set ✓ — leave blank to keep" : f.help ?? "Write-only: stored encrypted and never shown again."}>
        <Input type="password" autoComplete="new-password" value={String(value ?? "")} onChange={(e) => onChange(e.target.value)} placeholder={secretSet ? "••••••••  (unchanged)" : f.placeholder} />
      </Field>
    );
  }

  switch (f.type) {
    case "boolean":
      return (
        <div className="flex items-center justify-between gap-3 rounded-lg border border-line px-3 py-2.5">
          <div>
            <p className="text-[13px] font-medium text-ink">{f.label}</p>
            {f.help ? <p className="text-xs text-muted">{f.help}</p> : null}
          </div>
          <Toggle checked={Boolean(value)} onChange={onChange} label={f.label} />
        </div>
      );
    case "textarea":
      return (
        <Field label={label} hint={f.help}>
          <Textarea rows={4} value={String(value ?? "")} onChange={(e) => onChange(e.target.value)} placeholder={f.placeholder} />
        </Field>
      );
    case "number":
      return (
        <Field label={label} hint={f.help}>
          <Input type="number" min={f.min} max={f.max} value={value === null || value === undefined ? "" : String(value)} onChange={(e) => onChange(e.target.value)} placeholder={f.placeholder} />
        </Field>
      );
    case "select":
      return (
        <Field label={label} hint={f.help}>
          <Select value={String(value ?? "")} onChange={(e) => onChange(e.target.value)}>
            {!f.required ? <option value="">—</option> : null}
            {(f.options ?? []).map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </Select>
        </Field>
      );
    case "multiselect": {
      const selected = Array.isArray(value) ? (value as string[]) : [];
      return (
        <Field label={label} hint={f.help}>
          <div className="flex flex-wrap gap-1.5">
            {(f.options ?? []).map((o) => {
              const on = selected.includes(o.value);
              return (
                <button
                  key={o.value}
                  type="button"
                  aria-pressed={on}
                  onClick={() => onChange(on ? selected.filter((x) => x !== o.value) : [...selected, o.value])}
                  className={cn("h-8 rounded-full border px-3 text-[12.5px] font-medium", on ? "border-accent bg-accent-soft text-accent" : "border-line text-ink-2 hover:border-line-strong")}
                >
                  {o.label}
                </button>
              );
            })}
          </div>
        </Field>
      );
    }
    case "string_list": {
      const list = Array.isArray(value) ? (value as string[]) : [];
      return (
        <Field label={label} hint={f.help ?? "One per line."}>
          <Textarea rows={3} value={list.join("\n")} onChange={(e) => onChange(e.target.value.split("\n"))} placeholder={f.placeholder} />
        </Field>
      );
    }
    default:
      return (
        <Field label={label} hint={f.help}>
          <Input value={String(value ?? "")} onChange={(e) => onChange(e.target.value)} placeholder={f.placeholder} />
        </Field>
      );
  }
}

/* ------------------------------------------------------------------ */
/* Connect your site                                                    */
/* ------------------------------------------------------------------ */

type SiteTab = "nextjs" | "widget" | "wordpress" | "rest";

function ConnectSite({ onSetup, manageReason }: { onSetup: (kind: ConnectionKind) => void; manageReason: string | null }) {
  const [tab, setTab] = useState<SiteTab>("nextjs");
  const [origin, setOrigin] = useState("https://YOUR-LAYERFLOW-DOMAIN");
  useEffect(() => setOrigin(window.location.origin), []);

  return (
    <Section
      className="mt-12"
      title="Connect your site"
      subtitle="Copy-ready snippets for your stack. Use an API key from API keys & SDK; the API base is this LayerFlow server."
    >
      <Card>
        <Tabs<SiteTab>
          className="px-3"
          value={tab}
          onChange={setTab}
          tabs={[
            { value: "nextjs", label: "Next.js" },
            { value: "widget", label: "Embed widget" },
            { value: "wordpress", label: "WordPress" },
            { value: "rest", label: "Any site / REST" },
          ]}
        />
        <div className="space-y-4 p-4 sm:p-5">
          {tab === "nextjs" ? <NextjsSnippets origin={origin} onSetup={() => onSetup("nextjs")} manageReason={manageReason} /> : null}
          {tab === "widget" ? <WidgetSnippets origin={origin} /> : null}
          {tab === "wordpress" ? <WordpressSnippets origin={origin} onSetup={onSetup} manageReason={manageReason} /> : null}
          {tab === "rest" ? <RestSnippets origin={origin} /> : null}
        </div>
      </Card>
    </Section>
  );
}

function Step({ n, title, children }: { n: number; title: string; children?: ReactNode }) {
  return (
    <div className="flex gap-3">
      <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-accent-soft text-[12px] font-semibold text-accent">{n}</span>
      <div className="min-w-0 flex-1 space-y-2.5">
        <p className="pt-0.5 text-[13.5px] font-medium text-ink">{title}</p>
        {children}
      </div>
    </div>
  );
}

function NextjsSnippets({ origin, onSetup, manageReason }: { origin: string; onSetup: () => void; manageReason: string | null }) {
  const env = `# .env.local (and your hosting provider's environment settings)
LAYERFLOW_API_URL=${origin}
LAYERFLOW_API_KEY=lf_pk_xxxxxxxx           # scopes: content:read + datasets:read
LAYERFLOW_WEBHOOK_SECRET=the-same-secret-as-the-connection`;

  const lib = `// lib/layerflow.ts — server-only (reads the API key)
const API = (process.env.LAYERFLOW_API_URL || "").replace(/\\/$/, "");
const KEY = process.env.LAYERFLOW_API_KEY || "";

async function lf<T>(path: string): Promise<T> {
  const res = await fetch(\`\${API}/api/public/v1\${path}\`, {
    headers: { Authorization: \`Bearer \${KEY}\`, Accept: "application/json" },
    next: { revalidate: 300, tags: ["layerflow"] },
  });
  if (!res.ok) throw new Error(\`LayerFlow \${path} failed: \${res.status}\`);
  return res.json() as Promise<T>;
}

/** Published posts, newest first. */
export function getPosts(opts: { limit?: number; tag?: string } = {}) {
  const q = new URLSearchParams({ limit: String(opts.limit ?? 20) });
  if (opts.tag) q.set("tag", opts.tag);
  return lf<{ items: any[]; total: number }>(\`/content?\${q}\`);
}

/** One published post by slug, or null. */
export async function getPost(slug: string) {
  try {
    return await lf<any>(\`/content/\${encodeURIComponent(slug)}\`);
  } catch {
    return null;
  }
}

/** Records from a public dataset, e.g. getRecords("colleges", { sort: "nirf_rank:asc" }). */
export function getRecords(dataset: string, opts: { q?: string; limit?: number; sort?: string } = {}) {
  const q = new URLSearchParams({ limit: String(opts.limit ?? 50) });
  if (opts.q) q.set("q", opts.q);
  if (opts.sort) q.set("sort", opts.sort);
  return lf<{ items: any[]; total: number }>(\`/datasets/\${encodeURIComponent(dataset)}/records?\${q}\`);
}`;

  const route = `// app/api/layerflow/route.ts — LayerFlow calls this when content is published
import { createHmac, timingSafeEqual } from "node:crypto";
import { revalidatePath } from "next/cache";

export const runtime = "nodejs";

function validSignature(raw: string, header: string | null, secret: string) {
  if (!header?.startsWith("sha256=")) return false;
  const expected = createHmac("sha256", secret).update(raw).digest("hex");
  const given = header.slice("sha256=".length);
  if (given.length !== expected.length) return false;
  return timingSafeEqual(Buffer.from(given, "hex"), Buffer.from(expected, "hex"));
}

export async function POST(req: Request) {
  const secret = process.env.LAYERFLOW_WEBHOOK_SECRET;
  if (!secret) return Response.json({ error: "LAYERFLOW_WEBHOOK_SECRET not set" }, { status: 500 });

  const raw = await req.text(); // verify the RAW body, before parsing
  if (!validSignature(raw, req.headers.get("x-layerflow-signature"), secret)) {
    return Response.json({ error: "invalid signature" }, { status: 401 });
  }

  const event = JSON.parse(raw) as { event: string; content?: { slug: string } };
  revalidatePath("/", "layout");
  if (event.content?.slug) revalidatePath(\`/news/\${event.content.slug}\`);
  return Response.json({ ok: true, event: event.event });
}`;

  return (
    <div className="space-y-6">
      <p className="text-[13px] text-ink-2">Content stays in LayerFlow. Your site fetches it with ISR caching, and LayerFlow pings the site the moment something is published. No rebuilds, no redeploys.</p>
      <Step n={1} title="Add the environment variables">
        <CodeBlock code={env} title=".env.local" />
      </Step>
      <Step n={2} title="Add the client: lib/layerflow.ts">
        <CodeBlock code={lib} title="lib/layerflow.ts" />
      </Step>
      <Step n={3} title="Add the webhook receiver">
        <CodeBlock code={route} title="app/api/layerflow/route.ts" />
      </Step>
      <Step n={4} title="Create a Next.js connection with the same secret">
        <div className="flex flex-wrap items-center gap-3">
          <Button variant="primary" icon={<Plus className="size-3.5" />} disabledReason={manageReason} onClick={onSetup}>
            Set up Next.js connection
          </Button>
          <span className="text-[12.5px] text-muted">Webhook URL: https://your-site.com/api/layerflow</span>
        </div>
      </Step>
    </div>
  );
}

function WidgetSnippets({ origin }: { origin: string }) {
  const script = `<script src="${origin}/widget.js"
        data-key="lf_pk_…"
        data-dataset="colleges"
        data-title="Compare colleges"
        data-color="#2563eb"
        defer></script>`;
  const attrs: [string, string][] = [
    ["data-key", "API key with only the assistant:chat scope (it is visible in the page source)"],
    ["data-dataset", "Dataset slug to answer from — or use data-assistant"],
    ["data-assistant", "A comparison assistant agent id (uses its instructions and dataset)"],
    ["data-title", "Header text"],
    ["data-color", "Brand colour (hex)"],
    ["data-position", "right (default) or left for the floating bubble"],
  ];
  return (
    <div className="space-y-5">
      <p className="text-[13px] text-ink-2">One script tag adds a chat assistant that answers questions and compares records side by side. Works on plain HTML, WordPress, Webflow, Shopify and Next.js.</p>
      <CodeBlock code={script} title="HTML · before </body>" />
      <div className="overflow-hidden rounded-xl border border-line">
        <table className="w-full text-[12.5px]">
          <tbody>
            {attrs.map(([k, v]) => (
              <tr key={k} className="border-b border-line last:border-0">
                <td className="w-[150px] px-3 py-2 align-top font-mono text-ink">{k}</td>
                <td className="px-3 py-2 text-ink-2">{v}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-[12.5px] text-muted">
        Control it from the page: <code className="font-mono text-ink-2">window.LayerFlow.open()</code>, <code className="font-mono text-ink-2">.close()</code>,{" "}
        <code className="font-mono text-ink-2">.ask(&quot;Compare IIT Bombay and BITS Pilani&quot;)</code>.
      </p>
    </div>
  );
}

function WordpressSnippets({ origin, onSetup, manageReason }: { origin: string; onSetup: (k: ConnectionKind) => void; manageReason: string | null }) {
  const shortcodes = `[layerflow_assistant dataset="colleges"]
[layerflow_posts limit="5"]`;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <div className="rounded-xl border border-line p-4">
        <p className="text-[11px] font-semibold tracking-wider text-muted uppercase">Option A · fastest</p>
        <p className="mt-1 text-[14px] font-semibold text-ink">No plugin: application password</p>
        <ol className="mt-3 list-decimal space-y-1.5 pl-4 text-[13px] text-ink-2">
          <li>In WordPress: Users → Profile → Application Passwords → name it “LayerFlow” → Add. Copy the password.</li>
          <li>Create a WordPress connection with the site URL, username and that password.</li>
          <li>Test it, then add it to your workflow&apos;s Auto Publisher.</li>
        </ol>
        <Button className="mt-4" variant="primary" icon={<Plus className="size-3.5" />} disabledReason={manageReason} onClick={() => onSetup("wordpress")}>
          Set up WordPress connection
        </Button>
      </div>
      <div className="rounded-xl border border-line p-4">
        <p className="text-[11px] font-semibold tracking-wider text-muted uppercase">Option B · more features</p>
        <p className="mt-1 text-[14px] font-semibold text-ink">LayerFlow Connector plugin</p>
        <ol className="mt-3 list-decimal space-y-1.5 pl-4 text-[13px] text-ink-2">
          <li>
            Zip <span className="font-mono text-[12px]">integrations/wordpress/layerflow-connector</span> → Plugins → Add New → Upload → Activate.
          </li>
          <li>
            Settings → LayerFlow: URL <span className="font-mono text-[12px] break-all">{origin}</span>, a server key (content:read + datasets:read) and an assistant key (assistant:chat only).
          </li>
          <li>
            Add a Webhook connection to <span className="font-mono text-[12px] break-all">https://your-blog.com/wp-json/layerflow/v1/publish</span> with the same secret.
          </li>
        </ol>
        <CodeBlock className="mt-3" code={shortcodes} title="Shortcodes" />
        <Button className="mt-3" icon={<Plus className="size-3.5" />} disabledReason={manageReason} onClick={() => onSetup("webhook")}>
          Add webhook connection
        </Button>
      </div>
    </div>
  );
}

function RestSnippets({ origin }: { origin: string }) {
  const base = `${origin}/api/public/v1`;
  const content = `curl "${base}/content?limit=10" \\
  -H "Authorization: Bearer lf_pk_…"`;
  const records = `curl "${base}/datasets/colleges/records?sort=nirf_rank:asc&limit=20" \\
  -H "Authorization: Bearer lf_pk_…"`;
  const chat = `curl -X POST "${base}/chat" \\
  -H "Authorization: Bearer lf_pk_…" \\
  -H "Content-Type: application/json" \\
  -d '{"dataset":"colleges","message":"IIT Delhi vs NIT Trichy on fees"}'`;
  const rss = `${base}/rss.xml?key=lf_pk_…`;
  return (
    <div className="space-y-4">
      <p className="text-[13px] text-ink-2">Every endpoint is plain HTTPS + JSON with open CORS. Send the key as <code className="font-mono text-ink">Authorization: Bearer</code>.</p>
      <div className="grid gap-4 lg:grid-cols-2">
        <CodeBlock code={content} title="Published content · content:read" />
        <CodeBlock code={records} title="Dataset records · datasets:read" />
        <CodeBlock code={chat} title="Assistant · assistant:chat" />
        <CodeBlock code={rss} title="RSS 2.0 feed · content:read" />
      </div>
    </div>
  );
}
