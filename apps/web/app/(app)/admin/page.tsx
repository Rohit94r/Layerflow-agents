"use client";

import { useQuery } from "@tanstack/react-query";
import { format, parseISO } from "date-fns";
import { Ban, CheckCircle2, Pencil, ShieldCheck, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Kpi, SearchInput, inr } from "@/components/platform/kit";
import { Badge, Button, Card, Checkbox, Dialog, EmptyState, ErrorState, Field, Input, PageHeader, PermissionDenied, Select, Skeleton, Tabs, Textarea, Toggle, type Tone, th, td } from "@/components/ui";
import { del, get, put, patch } from "@/lib/api";
import { ago, dateTime, num } from "@/lib/format";
import { useAction, useDebounced } from "@/lib/hooks";
import { useWorkspace } from "@/lib/workspace";

type PlanKey = "free" | "starter" | "pro" | "business" | "enterprise";
type Source = "free" | "complimentary" | "cash" | "paid";

interface Overview {
  totals: Record<"users" | "workspaces" | "agents" | "runs_24h" | "new_users_7d" | "new_users_30d" | "active_24h" | "active_7d" | "never_signed_in" | "paying" | "complimentary" | "cash_collected_inr", number>;
  by_plan: { plan: PlanKey; name: string; count: number }[];
  by_source: Record<Source, number>;
  signups_by_day: { day: string; signups: number; active: number }[];
  expiring: { slug: string; name: string; plan: string; expires_at: string }[];
  recent_users: { id: string; email: string; name: string | null; created_at: string }[];
}
interface AdminUser {
  id: string;
  email: string;
  name: string | null;
  role: string;
  active: boolean;
  is_platform_admin: boolean;
  created_at: string;
  last_login_at: string | null;
  workspace: { slug: string; name: string; plan: PlanKey };
  workspaces: number;
  runs: number;
}
interface SubRow {
  slug: string;
  name: string;
  status: string;
  plan: PlanKey;
  source: Source;
  expires_at: string | null;
  amount_inr: number | null;
  note: string;
  updated_at?: string;
  created_at: string;
  owner: { email: string; name: string | null } | null;
  members: number;
  runs_24h: number;
  full_access: boolean;
  limit_overrides: Partial<Record<LimitKey, number>>;
  limits: Record<LimitKey, number> & { premium_agents: boolean };
}
type LimitKey = "agents" | "concurrent_runs" | "runs_per_day" | "records" | "members" | "api_calls_per_day";
interface Subs {
  plans: { key: PlanKey; name: string; price_inr_month: number | null; limits: Record<LimitKey, number> }[];
  items: SubRow[];
}

const SOURCE_LABEL: Record<Source, string> = { free: "Free", complimentary: "Complimentary", cash: "Cash", paid: "Paid" };
const SOURCE_TONE: Record<Source, Tone> = { free: "neutral", complimentary: "accent", cash: "ok", paid: "ok" };
const PLAN_TONE: Record<string, Tone> = { free: "neutral", starter: "info", pro: "accent", business: "ok", enterprise: "warn" };

type Tab = "overview" | "users" | "subscriptions";

export default function AdminPage() {
  const ws = useWorkspace();
  const [tab, setTab] = useState<Tab>("overview");
  if (!ws.isPlatformAdmin) return <PermissionDenied message="The admin console is only for platform admins." />;
  return (
    <div className="mx-auto max-w-[1200px]">
      <PageHeader title="Admin" subtitle="Users, usage and subscriptions across LayerFlow." />
      <Tabs<Tab>
        className="mb-6"
        value={tab}
        onChange={setTab}
        tabs={[
          { value: "overview", label: "Overview" },
          { value: "users", label: "Users" },
          { value: "subscriptions", label: "Subscriptions" },
        ]}
      />
      {tab === "overview" ? <OverviewTab goto={setTab} /> : tab === "users" ? <UsersTab /> : <SubscriptionsTab />}
    </div>
  );
}

function dayLabel(d: string) {
  try {
    return format(parseISO(d), "d MMM");
  } catch {
    return d;
  }
}

function OverviewTab({ goto }: { goto: (t: Tab) => void }) {
  const q = useQuery({ queryKey: ["admin-overview"], queryFn: () => get<Overview>("/admin/overview"), refetchInterval: 30_000 });
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const o = q.data;
  if (!o)
    return (
      <div className="space-y-6">
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          {Array.from({ length: 8 }).map((_, i) => (
            <Skeleton key={i} className="h-[92px] rounded-xl" />
          ))}
        </div>
        <Skeleton className="h-72 rounded-xl" />
      </div>
    );
  const t = o.totals;
  const maxPlan = Math.max(1, ...o.by_plan.map((p) => p.count));
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Kpi label="Total users" value={num(t.users)} hint={`${t.workspaces} workspaces`} />
        <Kpi label="New · 7 days" value={num(t.new_users_7d)} hint={`${t.new_users_30d} in 30 days`} tone="accent" />
        <Kpi label="Active · 24h" value={num(t.active_24h)} hint={`${t.active_7d} in 7 days`} tone="ok" />
        <Kpi label="Never signed in" value={num(t.never_signed_in)} hint="Created but no login yet" />
        <Kpi label="Paying (cash/manual)" value={num(t.paying)} hint={t.cash_collected_inr ? `${inr(t.cash_collected_inr)} recorded` : "No payments recorded"} />
        <Kpi label="Complimentary" value={num(t.complimentary)} hint="Granted free access" />
        <Kpi label="Agents created" value={num(t.agents)} />
        <Kpi label="Runs · 24h" value={num(t.runs_24h)} />
      </div>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3 [&>*]:min-w-0">
        <Card className="p-5 lg:col-span-2">
          <p className="mb-3 text-[13.5px] font-semibold text-ink">Sign-ups and active users · 30 days</p>
          <div style={{ height: 230 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={o.signups_by_day} margin={{ top: 4, right: 4, left: -20, bottom: 0 }}>
                <CartesianGrid vertical={false} stroke="var(--line)" />
                <XAxis dataKey="day" tickFormatter={dayLabel} tick={{ fontSize: 11 }} interval={4} tickLine={false} axisLine={false} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11 }} tickLine={false} axisLine={false} />
                <Tooltip labelFormatter={(l) => dayLabel(String(l))} />
                <Bar dataKey="signups" name="New users" fill="var(--accent)" radius={[3, 3, 0, 0]} />
                <Bar dataKey="active" name="Active users" fill="var(--ok)" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card className="p-5">
          <p className="mb-3 text-[13.5px] font-semibold text-ink">Workspaces by plan</p>
          <ul className="space-y-3">
            {o.by_plan.map((p) => (
              <li key={p.plan}>
                <div className="mb-1 flex justify-between text-[12.5px]">
                  <span className="text-ink-2">{p.name}</span>
                  <span className="font-medium text-ink tabular">{p.count}</span>
                </div>
                <div className="h-1.5 rounded-full bg-surface-2">
                  <div className="h-full rounded-full bg-accent" style={{ width: `${(p.count / maxPlan) * 100}%` }} />
                </div>
              </li>
            ))}
          </ul>
          <button type="button" onClick={() => goto("subscriptions")} className="mt-4 text-[12.5px] font-medium text-ink-2 hover:text-accent">
            Manage subscriptions →
          </button>
        </Card>
      </div>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2 [&>*]:min-w-0">
        <Card className="p-5">
          <p className="mb-3 text-[13.5px] font-semibold text-ink">Latest sign-ups</p>
          {o.recent_users.length === 0 ? (
            <p className="text-[13px] text-muted">No users yet.</p>
          ) : (
            <ul className="space-y-2.5">
              {o.recent_users.map((u) => (
                <li key={u.id} className="flex items-center justify-between gap-3 text-[13px]">
                  <span className="min-w-0">
                    <span className="block truncate font-medium text-ink">{u.name || u.email}</span>
                    {u.name ? <span className="block truncate text-[12px] text-muted">{u.email}</span> : null}
                  </span>
                  <span className="shrink-0 text-[12px] text-muted">{ago(u.created_at)}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card className="p-5">
          <p className="mb-3 text-[13.5px] font-semibold text-ink">Subscriptions ending within 14 days</p>
          {o.expiring.length === 0 ? (
            <p className="text-[13px] text-muted">Nothing expiring soon.</p>
          ) : (
            <ul className="space-y-2.5">
              {o.expiring.map((e) => (
                <li key={e.slug} className="flex items-center justify-between gap-3 text-[13px]">
                  <span className="truncate font-medium text-ink">
                    {e.name} <Badge tone={PLAN_TONE[e.plan] ?? "neutral"}>{e.plan}</Badge>
                  </span>
                  <span className="shrink-0 text-[12px] text-warn">{dateTime(e.expires_at, "d MMM yyyy")}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}

function UsersTab() {
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const debounced = useDebounced(search, 300);
  const q = useQuery({
    queryKey: ["admin-users", debounced, page],
    queryFn: () => get<{ items: AdminUser[]; total: number; page: number; page_size: number }>("/admin/users", { q: debounced, page, page_size: 25 }),
    placeholderData: (prev) => prev,
  });
  const toggle = useAction((u: AdminUser) => patch(`/admin/users/${u.id}`, { active: !u.active }), {
    success: (_r, u) => (u.active ? `${u.email} disabled and signed out` : `${u.email} enabled`),
    invalidate: [["admin-users"]],
  });
  const [toDelete, setToDelete] = useState<AdminUser | null>(null);
  const remove = useAction((u: AdminUser) => del<{ workspaces_removed: number }>(`/admin/users/${u.id}`), {
    success: (r, u) => `${u.email} deleted with ${r.workspaces_removed} workspace${r.workspaces_removed === 1 ? "" : "s"} and all their data`,
    invalidate: [["admin-users"], ["admin-overview"], ["admin-subs"]],
    onSuccess: () => setToDelete(null),
  });
  const total = q.data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / 25));
  return (
    <Card>
      <Dialog
        open={toDelete !== null}
        onClose={() => setToDelete(null)}
        title="Delete this user and all their data?"
        footer={
          <>
            <Button variant="secondary" onClick={() => setToDelete(null)}>Cancel</Button>
            <Button variant="danger" loading={remove.isPending} onClick={() => toDelete && remove.mutate(toDelete)}>Delete everything</Button>
          </>
        }
      >
        <p className="text-[13px] text-ink-2">
          {toDelete?.email} will be removed for good, together with their workspace, agents, runs, content, datasets, connections, leads and
          API keys. This cannot be undone.
        </p>
      </Dialog>
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 pt-4 pb-3">
        <p className="text-[13.5px] font-semibold text-ink">{num(total)} users</p>
        <SearchInput value={search} onChange={(v) => { setSearch(v); setPage(1); }} placeholder="Search name or email…" className="w-64" />
      </div>
      {q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !q.data ? (
        <div className="p-5">
          <Skeleton className="h-48" />
        </div>
      ) : q.data.items.length === 0 ? (
        <EmptyState title="No users found" body="Try a different search." />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-[13px]">
            <thead>
              <tr className="border-y border-line bg-surface-2">
                <th className={th}>User</th>
                <th className={th}>Workspace</th>
                <th className={th}>Plan</th>
                <th className={th}>Joined</th>
                <th className={th}>Last sign-in</th>
                <th className={th}>Runs</th>
                <th className={th} />
              </tr>
            </thead>
            <tbody>
              {q.data.items.map((u) => (
                <tr key={u.id} className="border-b border-line last:border-0">
                  <td className={td}>
                    <span className="flex items-center gap-1.5 font-medium text-ink">
                      {u.name || u.email}
                      {u.is_platform_admin ? <ShieldCheck className="size-3.5 text-accent" aria-label="Platform admin" /> : null}
                      {!u.active ? <Badge tone="bad">disabled</Badge> : null}
                    </span>
                    {u.name ? <span className="block text-[12px] text-muted">{u.email}</span> : null}
                  </td>
                  <td className={td}>
                    {u.workspace.name}
                    <span className="block text-[12px] text-muted">{u.workspaces} workspace{u.workspaces === 1 ? "" : "s"}</span>
                  </td>
                  <td className={td}>
                    <Badge tone={PLAN_TONE[u.workspace.plan] ?? "neutral"}>{u.workspace.plan}</Badge>
                  </td>
                  <td className={td}>{ago(u.created_at)}</td>
                  <td className={td}>{u.last_login_at ? ago(u.last_login_at) : <span className="text-muted">never</span>}</td>
                  <td className={`${td} tabular`}>{num(u.runs)}</td>
                  <td className={`${td} text-right`}>
                    <Button
                      size="xs"
                      variant="ghost"
                      icon={u.active ? <Ban className="size-3" /> : <CheckCircle2 className="size-3" />}
                      loading={toggle.isPending && toggle.variables?.id === u.id}
                      onClick={() => toggle.mutate(u)}
                    >
                      {u.active ? "Disable" : "Enable"}
                    </Button>
                    {!u.is_platform_admin ? (
                      <Button size="xs" variant="ghost" icon={<Trash2 className="size-3" />} onClick={() => setToDelete(u)}>
                        Delete
                      </Button>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {pages > 1 ? (
        <div className="flex items-center justify-between border-t border-line px-5 py-3 text-[12.5px] text-ink-2">
          <span>
            Page {page} of {pages}
          </span>
          <span className="flex gap-2">
            <Button size="xs" variant="secondary" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
              Previous
            </Button>
            <Button size="xs" variant="secondary" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>
              Next
            </Button>
          </span>
        </div>
      ) : null}
    </Card>
  );
}

function SubscriptionsTab() {
  const q = useQuery({ queryKey: ["admin-subs"], queryFn: () => get<Subs>("/admin/subscriptions") });
  const [search, setSearch] = useState("");
  const [editing, setEditing] = useState<SubRow | null>(null);
  const rows = useMemo(() => {
    const s = search.trim().toLowerCase();
    return (q.data?.items ?? []).filter((r) => !s || r.name.toLowerCase().includes(s) || r.slug.includes(s) || (r.owner?.email ?? "").toLowerCase().includes(s));
  }, [q.data, search]);
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  return (
    <>
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 pt-4 pb-3">
          <div>
            <p className="text-[13.5px] font-semibold text-ink">Subscriptions</p>
            <p className="text-[12px] text-muted">Grant a plan by hand: free access for your own accounts, or record a cash payment.</p>
          </div>
          <SearchInput value={search} onChange={setSearch} placeholder="Search workspace or owner…" className="w-64" />
        </div>
        {!q.data ? (
          <div className="p-5">
            <Skeleton className="h-48" />
          </div>
        ) : rows.length === 0 ? (
          <EmptyState title="No workspaces found" />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-[13px]">
              <thead>
                <tr className="border-y border-line bg-surface-2">
                  <th className={th}>Workspace</th>
                  <th className={th}>Owner</th>
                  <th className={th}>Plan</th>
                  <th className={th}>Type</th>
                  <th className={th}>Access</th>
                  <th className={th}>Ends</th>
                  <th className={th}>Paid</th>
                  <th className={th} />
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.slug} className="border-b border-line last:border-0">
                    <td className={td}>
                      <span className="font-medium text-ink">{r.name}</span>
                      {r.status === "suspended" ? <Badge tone="bad" className="ml-1.5">suspended</Badge> : null}
                      <span className="block text-[12px] text-muted">{r.members} member{r.members === 1 ? "" : "s"} · {r.runs_24h} runs today</span>
                    </td>
                    <td className={td}>{r.owner?.email ?? <span className="text-muted">—</span>}</td>
                    <td className={td}>
                      <Badge tone={PLAN_TONE[r.plan] ?? "neutral"}>{r.plan}</Badge>
                    </td>
                    <td className={td}>
                      <Badge tone={SOURCE_TONE[r.source]}>{SOURCE_LABEL[r.source]}</Badge>
                      {r.note ? <span className="mt-0.5 block max-w-[200px] truncate text-[12px] text-muted" title={r.note}>{r.note}</span> : null}
                    </td>
                    <td className={td}>
                      {r.full_access ? (
                        <Badge tone="ok">
                          <ShieldCheck className="size-3" aria-hidden /> Full access
                        </Badge>
                      ) : (
                        <span className="text-[12.5px] text-ink-2">
                          {limitText(r.limits?.agents)} agents · {limitText(r.limits?.concurrent_runs)} at once
                          {Object.keys(r.limit_overrides ?? {}).length ? <span className="block text-[11.5px] text-accent">custom limits</span> : null}
                        </span>
                      )}
                    </td>
                    <td className={td}>{r.expires_at ? dateTime(r.expires_at, "d MMM yyyy") : r.plan === "free" && !r.full_access ? "—" : "No expiry"}</td>
                    <td className={`${td} tabular`}>{r.amount_inr ? inr(r.amount_inr) : "—"}</td>
                    <td className={`${td} text-right`}>
                      <Button size="xs" variant="secondary" icon={<Pencil className="size-3" />} onClick={() => setEditing(r)}>
                        Manage
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      {editing && q.data ? <GrantDialog row={editing} plans={q.data.plans} onClose={() => setEditing(null)} /> : null}
    </>
  );
}

function GrantDialog({ row, plans, onClose }: { row: SubRow; plans: Subs["plans"]; onClose: () => void }) {
  const [plan, setPlan] = useState<PlanKey>(row.plan);
  const [source, setSource] = useState<Source>(row.source === "free" ? "complimentary" : row.source);
  const [expires, setExpires] = useState(row.expires_at ? row.expires_at.slice(0, 10) : "");
  const [amount, setAmount] = useState(row.amount_inr ? String(row.amount_inr) : "");
  const [note, setNote] = useState(row.note ?? "");
  const [full, setFull] = useState(Boolean(row.full_access));
  const [limits, setLimits] = useState<Partial<Record<LimitKey, number>>>(row.limit_overrides ?? {});
  const planLimits = plans.find((p) => p.key === plan)?.limits;
  const granted = plan !== "free" || full;
  const paid = source === "cash" || source === "paid";
  const save = useAction(
    () =>
      put(`/admin/subscriptions/${row.slug}`, {
        plan,
        source: granted ? source : "free",
        // Access runs through the end of the chosen day (UTC).
        expires_at: granted && expires ? `${expires}T23:59:59Z` : null,
        amount_inr: granted && paid && amount ? Number(amount) : null,
        note,
        full_access: full,
        limits: full ? {} : limits,
      }),
    { success: full ? `${row.name} now has full access` : `${row.name} is now on ${plan}`, invalidate: [["admin-subs"], ["admin-overview"], ["admin-users"]], onSuccess: onClose },
  );
  return (
    <Dialog
      open
      onClose={onClose}
      title={`Manage ${row.name}`}
      description={row.owner ? `Owner: ${row.owner.email}` : undefined}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" loading={save.isPending} onClick={() => save.mutate()}>
            Save
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <Field label="Plan">
          <Select value={plan} onChange={(e) => setPlan(e.target.value as PlanKey)} className="h-10">
            {plans.map((p) => (
              <option key={p.key} value={p.key}>
                {p.name}
                {p.price_inr_month ? ` — ${inr(p.price_inr_month)}/month` : ""}
              </option>
            ))}
          </Select>
        </Field>
        <div className="flex items-start justify-between gap-3 rounded-lg border border-line p-3">
          <div>
            <p className="text-[13.5px] font-semibold text-ink">Full access</p>
            <p className="text-[12.5px] text-muted">Every agent, unlimited runs at the same time, no daily or data limits. For your own team or a partner.</p>
          </div>
          <Toggle checked={full} onChange={setFull} label="Full access" />
        </div>
        {!full ? (
          <div className="rounded-lg border border-line p-3">
            <p className="text-[13.5px] font-semibold text-ink">Limits for this workspace</p>
            <p className="mb-3 text-[12.5px] text-muted">Empty = the plan&apos;s value. Tick “Unlimited” to remove a limit.</p>
            <div className="grid gap-3 sm:grid-cols-2">
              {LIMIT_FIELDS.map((f) => (
                <LimitInput
                  key={f.key}
                  label={f.label}
                  planValue={planLimits?.[f.key]}
                  value={limits[f.key]}
                  onChange={(v) =>
                    setLimits((cur) => {
                      const next = { ...cur };
                      if (v === undefined) delete next[f.key];
                      else next[f.key] = v;
                      return next;
                    })
                  }
                />
              ))}
            </div>
          </div>
        ) : null}
        {granted ? (
          <>
            <Field label="How is this paid?">
              <Select value={source} onChange={(e) => setSource(e.target.value as Source)} className="h-10">
                <option value="complimentary">Complimentary: free access, no payment</option>
                <option value="cash">Cash: customer paid me directly</option>
                <option value="paid">Paid: other payment you received</option>
              </Select>
            </Field>
            {paid ? (
              <Field label="Amount received (₹)" hint="For your records and the Overview totals">
                <Input type="number" min={0} value={amount} onChange={(e) => setAmount(e.target.value)} className="h-10" />
              </Field>
            ) : null}
            <Field label="Access ends" hint="Leave empty for no expiry. On this date the workspace drops back to Free.">
              <Input type="date" value={expires} min={new Date().toISOString().slice(0, 10)} onChange={(e) => setExpires(e.target.value)} className="h-10" />
            </Field>
          </>
        ) : (
          <p className="rounded-md bg-surface-2 px-3 py-2 text-[13px] text-ink-2">Free plan: any payment record and expiry will be cleared.</p>
        )}
        <Field label="Note" hint="Private, only visible to platform admins">
          <Textarea value={note} onChange={(e) => setNote(e.target.value)} rows={2} maxLength={500} placeholder="e.g. my second account / paid ₹5000 cash on 7 Dec" />
        </Field>
      </div>
    </Dialog>
  );
}

const LIMIT_FIELDS: { key: LimitKey; label: string }[] = [
  { key: "agents", label: "Agents they can have" },
  { key: "concurrent_runs", label: "Runs at the same time" },
  { key: "runs_per_day", label: "Runs per day" },
  { key: "members", label: "Team members" },
  { key: "records", label: "Data rows stored" },
  { key: "api_calls_per_day", label: "API calls per day" },
];

function limitText(v: number | undefined) {
  return v === undefined ? "—" : v < 0 ? "Unlimited" : num(v);
}

function LimitInput({ label, planValue, value, onChange }: { label: string; planValue?: number; value?: number; onChange: (v: number | undefined) => void }) {
  const unlimited = value === -1;
  return (
    <Field label={label} hint={`Plan: ${limitText(planValue)}`}>
      <div className="flex items-center gap-2">
        <Input
          type="number"
          min={0}
          disabled={unlimited}
          value={value === undefined || unlimited ? "" : String(value)}
          placeholder={unlimited ? "Unlimited" : planValue !== undefined ? String(planValue < 0 ? "Unlimited" : planValue) : ""}
          onChange={(e) => onChange(e.target.value === "" ? undefined : Math.max(0, Math.floor(Number(e.target.value))))}
          className="h-9"
        />
        <label className="flex shrink-0 items-center gap-1.5 text-[12.5px] text-ink-2">
          <Checkbox checked={unlimited} onChange={(c) => onChange(c ? -1 : undefined)} label={`${label}: unlimited`} />
          Unlimited
        </label>
      </div>
    </Field>
  );
}
