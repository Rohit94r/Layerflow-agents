"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, ExternalLink, Mail, ShieldOff, Trash2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { Empty, FilterChips, SearchInput, StatusPill, usePermissions } from "@/components/platform/kit";
import { Banner, Button, Card, CardHeader, Checkbox, Drawer, Field, Input, PageHeader, QueryView, Skeleton, Stat, Tabs, Textarea, cn } from "@/components/ui";
import { del, get, patch, post } from "@/lib/api";
import { ago, dateTime, hostOf, pct } from "@/lib/format";
import { useAction, useDebounced } from "@/lib/hooks";
import type { OutreachMessage, OutreachSettings, OutreachStats, OutreachStatus, Paged, Suppression } from "@/lib/platform-types";

const PAGE = 20;

type Section = "messages" | "suppressions" | "settings";
type Group = "review" | "scheduled" | "sent" | "replied" | "failed" | "skipped" | "rejected";
const GROUPS: { value: Group; label: string; statuses: OutreachStatus[] }[] = [
  { value: "review", label: "To review", statuses: ["pending_review"] },
  { value: "scheduled", label: "Scheduled", statuses: ["scheduled"] },
  { value: "sent", label: "Sent", statuses: ["sent"] },
  { value: "replied", label: "Replied", statuses: ["replied"] },
  { value: "failed", label: "Failed", statuses: ["failed"] },
  { value: "skipped", label: "Skipped", statuses: ["skipped"] },
  { value: "rejected", label: "Rejected", statuses: ["rejected"] },
];
const EDITABLE: OutreachStatus[] = ["pending_review", "approved", "scheduled"];

const EMPTY_COPY: Record<Group, { title: string; body: string }> = {
  review: { title: "Nothing to review", body: "Drafted emails wait here. Nothing is ever sent until you approve it." },
  scheduled: { title: "Nothing scheduled", body: "Approved emails are queued here and sent within the daily cap and send window." },
  sent: { title: "Nothing sent yet", body: "Emails appear here once they have gone out." },
  replied: { title: "No replies recorded", body: "Mark a sent email as replied to stop its follow-ups." },
  failed: { title: "No failures", body: "Emails that could not be sent show up here, with the error." },
  skipped: { title: "Nothing skipped", body: "Emails skipped because the lead is suppressed or already replied show up here." },
  rejected: { title: "Nothing rejected", body: "Rejected drafts are kept here and never sent." },
};

export default function OutreachPage() {
  const [section, setSection] = useState<Section>("messages");
  const stats = useQuery({ queryKey: ["outreach", "stats"], queryFn: () => get<OutreachStats>("/outreach/stats"), refetchInterval: 15000 });
  const s = stats.data;
  const by = s?.by_status ?? {};
  return (
    <div className="mx-auto max-w-[1200px]">
      <PageHeader title="Outreach" subtitle="Personal emails drafted by your Lead Room. Review and approve them; nothing is sent until you do." />

      <div className="mb-5 grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Stat label="To review" value={s ? (by.pending_review ?? 0) : "–"} tone={by.pending_review ? "bad" : undefined} />
        <Stat label="Scheduled" value={s ? (by.scheduled ?? 0) + (by.approved ?? 0) : "–"} />
        <Stat label="Sent today" value={s ? `${s.sent_today} / ${s.daily_cap}` : "–"} hint="daily cap" />
        <Stat label="Reply rate" value={s ? (s.reply_rate === null ? "–" : pct(s.reply_rate / 100, 1)) : "–"} />
        <Stat label="Suppressed" value={s ? s.suppressed : "–"} hint="never contacted" />
      </div>

      <Tabs<Section>
        className="mb-5"
        value={section}
        onChange={setSection}
        tabs={[
          { value: "messages", label: "Emails" },
          { value: "suppressions", label: "Suppressions", count: s?.suppressed },
          { value: "settings", label: "Settings" },
        ]}
      />
      {section === "messages" ? <Messages by={by} /> : null}
      {section === "suppressions" ? <Suppressions /> : null}
      {section === "settings" ? <Settings /> : null}
    </div>
  );
}

/* ---------------- Emails ---------------- */
function Messages({ by }: { by: Record<string, number> }) {
  const perms = usePermissions();
  const [group, setGroup] = useState<Group>("review");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<string[]>([]);
  const [openId, setOpenId] = useState<string | null>(null);
  const q = useDebounced(search.trim(), 300);
  const g = GROUPS.find((x) => x.value === group)!;
  const statusParam = g.statuses[0];

  const list = useQuery({
    queryKey: ["outreach", "messages", { status: statusParam, q, offset }],
    queryFn: () => get<{ items: OutreachMessage[]; total: number }>("/outreach/messages", { status: statusParam, q, limit: PAGE, offset }),
    placeholderData: keepPreviousData,
  });
  const changeGroup = (v: Group) => {
    setGroup(v);
    setOffset(0);
    setSelected([]);
  };
  const bulk = useAction((ids: string[]) => post<unknown>("/outreach/messages/approve-bulk", { ids }), {
    success: (_r, ids) => `${ids.length} email${ids.length === 1 ? "" : "s"} approved and scheduled`,
    invalidate: [["outreach"]],
    onSuccess: () => setSelected([]),
  });

  const items = list.data?.items ?? [];
  const allOn = items.length > 0 && items.every((m) => selected.includes(m.id));
  const canSelect = group === "review";

  return (
    <>
      <div className="mb-4 flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <FilterChips value={group} onChange={changeGroup} options={GROUPS.map((g2) => ({ value: g2.value, label: g2.label, count: g2.statuses.reduce((n, st) => n + (by[st] ?? 0), 0) }))} />
        <SearchInput
          value={search}
          onChange={(v) => {
            setSearch(v);
            setOffset(0);
          }}
          placeholder="Search company, email, subject…"
          className="w-full lg:w-72"
        />
      </div>

      <QueryView
        query={list}
        skeleton={<Skeleton className="h-64 rounded-xl" />}
        isEmpty={(d) => d.items.length === 0}
        empty={
          <Empty
            icon={<Mail />}
            title={q ? "Nothing matches" : EMPTY_COPY[group].title}
            body={q ? "Try another search term." : EMPTY_COPY[group].body}
            action={
              !q && group === "review" ? (
                <Link href="/rooms" className="text-[13px] font-medium text-accent hover:underline">
                  Set up the Lead Room →
                </Link>
              ) : undefined
            }
          />
        }
      >
        {(data) => (
          <>
            {canSelect ? (
              <div className="mb-2 flex items-center gap-3 text-[12.5px] text-ink-2">
                <Checkbox checked={allOn} onChange={(v) => setSelected(v ? items.map((m) => m.id) : [])} label="Select all on this page" />
                <span>Select all</span>
                <Button size="xs" variant="primary" className="ml-auto" loading={bulk.isPending} disabledReason={perms.reason("content.approve") ?? (selected.length ? null : "Select emails first")} onClick={() => bulk.mutate(selected)}>
                  Approve {selected.length || ""} selected
                </Button>
              </div>
            ) : null}
            <div className={cn("overflow-hidden rounded-xl border border-line bg-surface shadow-sm transition-opacity", list.isPlaceholderData && "opacity-60")}>
              <ul className="divide-y divide-line">
                {data.items.map((m) => (
                  <li key={m.id} className="flex items-center gap-3 px-4 py-3 hover:bg-surface-2/60">
                    {canSelect ? <Checkbox checked={selected.includes(m.id)} onChange={(v) => setSelected(v ? [...selected, m.id] : selected.filter((x) => x !== m.id))} label={`Select ${m.company ?? m.lead_email}`} /> : null}
                    <button type="button" onClick={() => setOpenId(m.id)} className="flex min-w-0 flex-1 flex-col gap-1 text-left sm:flex-row sm:items-center sm:gap-5">
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-[14px] font-medium text-ink">{m.company || m.lead_name || m.lead_email}</span>
                        <span className="block truncate text-[12.5px] text-ink-2">{m.subject}</span>
                        <span className="block truncate text-[12px] text-muted">
                          {m.lead_email} · {m.campaign}
                          {m.step > 1 ? ` · follow-up ${m.step - 1}` : ""}
                        </span>
                      </span>
                      <span className="flex shrink-0 items-center gap-3">
                        <ScoreChip lead={m.lead} />
                        <StatusPill status={m.status} label={m.status === "scheduled" && m.scheduled_at ? `Sends ${dateTime(m.scheduled_at, "d MMM, HH:mm")}` : undefined} />
                        <span className="hidden w-20 text-right text-[12px] text-muted sm:inline">{ago(m.created_at)}</span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
            <Pager offset={offset} total={data.total} count={data.items.length} onChange={(o) => setOffset(o)} />
          </>
        )}
      </QueryView>

      <MessageDrawer id={openId} onClose={() => setOpenId(null)} />
    </>
  );
}

const scoreOf = (lead: Record<string, unknown>): number | null => {
  const v = lead?.score;
  return typeof v === "number" ? (v <= 1 ? Math.round(v * 100) : Math.round(v)) : null;
};

function ScoreChip({ lead }: { lead: Record<string, unknown> }) {
  const sc = scoreOf(lead);
  if (sc === null) return null;
  return (
    <span className="text-[12px] text-muted tabular" title="Lead score">
      <span className={cn("font-semibold", sc >= 70 ? "text-ok" : sc >= 40 ? "text-ink" : "text-warn")}>{sc}</span>
      <span>/100</span>
    </span>
  );
}

function Pager({ offset, total, count, onChange }: { offset: number; total: number; count: number; onChange: (o: number) => void }) {
  if (total <= PAGE && offset === 0) return <p className="mt-3 text-[12px] text-muted">{total} email{total === 1 ? "" : "s"}</p>;
  return (
    <div className="mt-3 flex items-center justify-between gap-3 text-[12px] text-muted">
      <span className="tabular">
        {offset + 1}–{offset + count} of {total}
      </span>
      <div className="flex items-center gap-1.5">
        <Button size="xs" icon={<ChevronLeft className="size-3.5" />} disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - PAGE))}>
          Previous
        </Button>
        <Button size="xs" disabled={offset + PAGE >= total} onClick={() => onChange(offset + PAGE)}>
          Next <ChevronRight className="size-3.5" />
        </Button>
      </div>
    </div>
  );
}

/* ---------------- Detail drawer ---------------- */
function MessageDrawer({ id, onClose }: { id: string | null; onClose: () => void }) {
  const q = useQuery({ queryKey: ["outreach", "item", id], queryFn: () => get<OutreachMessage>(`/outreach/messages/${id}`), enabled: Boolean(id) });
  return (
    <Drawer open={Boolean(id)} onClose={onClose} width="w-[640px]" title={q.data ? q.data.company || q.data.lead_email : "Email"} footer={q.data ? <Actions m={q.data} onDone={onClose} /> : undefined}>
      <QueryView query={q} skeleton={<Skeleton className="h-64 rounded-xl" />}>
        {(m) => <MessageBody key={`${m.id}-${m.updated_at}`} m={m} />}
      </QueryView>
    </Drawer>
  );
}

function MessageBody({ m }: { m: OutreachMessage }) {
  const perms = usePermissions();
  const editable = EDITABLE.includes(m.status);
  const [subject, setSubject] = useState(m.subject);
  const [body, setBody] = useState(m.body);
  const dirty = subject !== m.subject || body !== m.body;
  const save = useAction(() => patch<OutreachMessage>(`/outreach/messages/${m.id}`, { subject, body }), { success: "Saved", invalidate: [["outreach"]] });
  const sc = scoreOf(m.lead);
  const reason = typeof m.lead.reason === "string" ? m.lead.reason : null;
  const phone = typeof m.lead.phone === "string" ? m.lead.phone : null;
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2">
        <StatusPill status={m.status} />
        <span className="text-[12px] text-muted">
          {m.campaign}
          {m.step > 1 ? ` · follow-up ${m.step - 1}` : ""}
        </span>
        {m.scheduled_at && m.status !== "sent" ? <span className="text-[12px] text-muted">· sends {dateTime(m.scheduled_at)}</span> : null}
        {m.sent_at ? <span className="text-[12px] text-muted">· sent {dateTime(m.sent_at)}</span> : null}
        {m.replied_at ? <span className="text-[12px] text-ok">· replied {dateTime(m.replied_at)}</span> : null}
      </div>
      {m.error ? (
        <Banner tone="bad" title="Sending failed">
          {m.error}
        </Banner>
      ) : null}

      <dl className="grid grid-cols-[96px_1fr] gap-x-3 gap-y-1.5 rounded-xl border border-line bg-surface-2/60 p-4 text-[12.5px]">
        <dt className="text-muted">To</dt>
        <dd className="truncate text-ink">
          {m.lead_name ? `${m.lead_name} · ` : ""}
          {m.lead_email}
        </dd>
        <dt className="text-muted">Company</dt>
        <dd className="text-ink">{m.company || "–"}</dd>
        {m.website ? (
          <>
            <dt className="text-muted">Website</dt>
            <dd>
              <a href={m.website} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-accent hover:underline">
                {hostOf(m.website)} <ExternalLink className="size-3" />
              </a>
            </dd>
          </>
        ) : null}
        {phone ? (
          <>
            <dt className="text-muted">Phone</dt>
            <dd className="text-ink">{phone}</dd>
          </>
        ) : null}
        {sc !== null ? (
          <>
            <dt className="text-muted">Score</dt>
            <dd className="text-ink tabular">{sc}/100</dd>
          </>
        ) : null}
        {reason ? (
          <>
            <dt className="text-muted">Why a fit</dt>
            <dd className="text-ink-2">{reason}</dd>
          </>
        ) : null}
        {m.run_id ? (
          <>
            <dt className="text-muted">Drafted by</dt>
            <dd>
              <Link href={`/runs/${m.run_id}`} className="text-accent hover:underline">
                View run
              </Link>
            </dd>
          </>
        ) : null}
      </dl>

      <Field label="Subject">
        <Input value={subject} onChange={(e) => setSubject(e.target.value)} disabled={!editable} />
      </Field>
      <Field label="Message" hint={editable ? "An unsubscribe link and your postal address are added automatically when it is sent." : "This email can no longer be edited."}>
        <Textarea rows={14} value={body} onChange={(e) => setBody(e.target.value)} disabled={!editable} className="text-[13.5px] leading-relaxed" />
      </Field>
      {editable ? (
        <div className="flex justify-end">
          <Button loading={save.isPending} disabledReason={perms.reason("content.approve") ?? (!subject.trim() || !body.trim() ? "Subject and message are required" : dirty ? null : "No changes to save")} onClick={() => save.mutate(undefined)}>
            Save edits
          </Button>
        </div>
      ) : null}
    </div>
  );
}

function Actions({ m, onDone }: { m: OutreachMessage; onDone: () => void }) {
  const perms = usePermissions();
  const denied = perms.reason("content.approve");
  const [rejecting, setRejecting] = useState(false);
  const [why, setWhy] = useState("");
  const inv = [["outreach"]];
  const approve = useAction(() => post<OutreachMessage>(`/outreach/messages/${m.id}/approve`), {
    success: (r) => (r.scheduled_at ? `Approved. Sends ${dateTime(r.scheduled_at)}` : "Approved"),
    invalidate: inv,
    onSuccess: onDone,
  });
  const reject = useAction(() => post<OutreachMessage>(`/outreach/messages/${m.id}/reject`, why.trim() ? { reason: why.trim() } : {}), { success: "Rejected", invalidate: inv, onSuccess: onDone });
  const unschedule = useAction(() => post<OutreachMessage>(`/outreach/messages/${m.id}/unschedule`), { success: "Back in review", invalidate: inv, onSuccess: onDone });
  const replied = useAction(() => post<OutreachMessage>(`/outreach/messages/${m.id}/replied`), { success: "Marked as replied. Follow-ups stopped", invalidate: inv, onSuccess: onDone });

  if (rejecting)
    return (
      <>
        <Input value={why} onChange={(e) => setWhy(e.target.value)} placeholder="Reason (optional)" className="mr-auto max-w-xs" autoFocus />
        <Button onClick={() => setRejecting(false)}>Cancel</Button>
        <Button variant="danger" loading={reject.isPending} onClick={() => reject.mutate(undefined)}>
          Reject email
        </Button>
      </>
    );
  return (
    <>
      {m.status === "sent" ? (
        <Button loading={replied.isPending} disabledReason={denied} onClick={() => replied.mutate(undefined)}>
          Mark replied
        </Button>
      ) : null}
      {m.status === "approved" || m.status === "scheduled" ? (
        <Button loading={unschedule.isPending} disabledReason={denied} onClick={() => unschedule.mutate(undefined)}>
          Unschedule
        </Button>
      ) : null}
      {m.status === "pending_review" || m.status === "approved" || m.status === "scheduled" ? (
        <Button disabledReason={denied} onClick={() => setRejecting(true)}>
          Reject
        </Button>
      ) : null}
      {m.status === "pending_review" ? (
        <Button variant="primary" loading={approve.isPending} disabledReason={denied} onClick={() => approve.mutate(undefined)}>
          Approve and schedule
        </Button>
      ) : null}
    </>
  );
}

/* ---------------- Suppressions ---------------- */
function Suppressions() {
  const perms = usePermissions();
  const [search, setSearch] = useState("");
  const q = useDebounced(search.trim(), 300);
  const [email, setEmail] = useState("");
  const [note, setNote] = useState("");
  const list = useQuery({ queryKey: ["outreach", "suppressions", { q }], queryFn: () => get<{ items: Suppression[]; total: number }>("/outreach/suppressions", { q }), placeholderData: keepPreviousData });
  const add = useAction(() => post<Suppression>("/outreach/suppressions", { email: email.trim(), reason: "manual", note: note.trim() || undefined }), {
    success: "Added to the do-not-contact list",
    invalidate: [["outreach"]],
    onSuccess: () => {
      setEmail("");
      setNote("");
    },
  });
  const remove = useAction((id: string) => del<void>(`/outreach/suppressions/${id}`), { success: "Removed", invalidate: [["outreach"]] });
  const valid = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim()) || /^@[^\s@]+\.[^\s@]+$/.test(email.trim());
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader title="Do not contact" subtitle="Addresses and whole domains here are never emailed. People who click unsubscribe are added automatically." />
        <form
          className="flex flex-wrap items-end gap-3 p-4 sm:p-5"
          onSubmit={(e) => {
            e.preventDefault();
            if (valid) add.mutate(undefined);
          }}
        >
          <Field label="Address or @domain" className="min-w-[240px] flex-1">
            <Input value={email} onChange={(e) => setEmail(e.target.value)} placeholder="name@company.com or @company.com" />
          </Field>
          <Field label="Note (optional)" className="min-w-[200px] flex-1">
            <Input value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
          <Button type="submit" variant="primary" icon={<ShieldOff className="size-3.5" />} loading={add.isPending} disabledReason={perms.reason("content.approve") ?? (valid ? null : "Enter an email address or @domain.com")}>
            Add
          </Button>
        </form>
      </Card>
      <SearchInput value={search} onChange={setSearch} placeholder="Search suppressions…" className="w-full sm:w-72" />
      <QueryView query={list} skeleton={<Skeleton className="h-40 rounded-xl" />} isEmpty={(d) => d.items.length === 0} empty={<Empty icon={<ShieldOff />} title={q ? "Nothing matches" : "No suppressions yet"} body="Add an address or a whole domain (@company.com) that must never be contacted." />}>
        {(d) => (
          <div className="overflow-hidden rounded-xl border border-line bg-surface shadow-sm">
            <ul className="divide-y divide-line">
              {d.items.map((s) => (
                <li key={s.id} className="flex items-center gap-3 px-4 py-2.5">
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-[13.5px] font-medium text-ink">{s.email}</p>
                    <p className="truncate text-[12px] text-muted">
                      {s.reason.replace(/_/g, " ")}
                      {s.note ? ` · ${s.note}` : ""} · {ago(s.created_at)}
                    </p>
                  </div>
                  <Button size="xs" variant="ghost" icon={<Trash2 className="size-3.5" />} loading={remove.isPending && remove.variables === s.id} disabledReason={perms.reason("workspace.manage") ?? null} onClick={() => remove.mutate(s.id)} aria-label={`Remove ${s.email}`}>
                    Remove
                  </Button>
                </li>
              ))}
            </ul>
          </div>
        )}
      </QueryView>
    </div>
  );
}

/* ---------------- Settings ---------------- */
function Settings() {
  const q = useQuery({ queryKey: ["outreach", "settings"], queryFn: () => get<OutreachSettings>("/outreach/settings") });
  return (
    <QueryView query={q} skeleton={<Skeleton className="h-72 rounded-xl" />}>
      {(s) => <SettingsForm key={JSON.stringify(s)} s={s} />}
    </QueryView>
  );
}

function SettingsForm({ s }: { s: OutreachSettings }) {
  const perms = usePermissions();
  const reason = perms.reason("workspace.manage");
  const [cap, setCap] = useState(String(s.daily_cap));
  const [gap, setGap] = useState(String(s.min_gap_s));
  const [addr, setAddr] = useState(s.postal_address ?? "");
  const [start, setStart] = useState(String(s.send_window?.[0] ?? 9));
  const [end, setEnd] = useState(String(s.send_window?.[1] ?? 17));
  const next = useMemo<OutreachSettings>(() => ({ daily_cap: Number(cap), min_gap_s: Number(gap), postal_address: addr.trim(), send_window: [Number(start), Number(end)] }), [cap, gap, addr, start, end]);
  const dirty = JSON.stringify(next) !== JSON.stringify({ ...s, postal_address: (s.postal_address ?? "").trim() });
  const hours = [next.send_window[0], next.send_window[1]];
  const invalid =
    !Number.isInteger(next.daily_cap) || next.daily_cap < 1
      ? "Daily cap must be at least 1"
      : !Number.isFinite(next.min_gap_s) || next.min_gap_s < 0
        ? "Gap can't be negative"
        : hours.some((h) => !Number.isInteger(h) || h < 0 || h > 24) || hours[0] >= hours[1]
          ? "Send window: start must be earlier than end (0 to 24)"
          : null;
  const save = useAction(() => patch<OutreachSettings>("/outreach/settings", next), { success: "Outreach settings saved", invalidate: [["outreach"]] });
  const [touched, setTouched] = useState(false);
  useEffect(() => setTouched(dirty), [dirty]);
  return (
    <Card>
      <CardHeader title="Sending rules" subtitle="Keeps your sending safe and your domain reputation healthy." />
      <div className="space-y-5 p-4 sm:p-5">
        {!addr.trim() ? (
          <Banner tone="warn" title="Add a postal address">
            Commercial email laws (CAN-SPAM, GDPR) require a physical postal address in the footer of every message. Emails are not sent until one is set.
          </Banner>
        ) : null}
        <fieldset disabled={Boolean(reason)} className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Daily cap" hint="Most emails sent per day.">
              <Input type="number" min={1} value={cap} onChange={(e) => setCap(e.target.value)} />
            </Field>
            <Field label="Minimum gap (seconds)" hint="Pause between two emails.">
              <Input type="number" min={0} value={gap} onChange={(e) => setGap(e.target.value)} />
            </Field>
            <Field label="Send window start (hour)" hint="0 to 24, workspace timezone.">
              <Input type="number" min={0} max={24} value={start} onChange={(e) => setStart(e.target.value)} />
            </Field>
            <Field label="Send window end (hour)">
              <Input type="number" min={0} max={24} value={end} onChange={(e) => setEnd(e.target.value)} />
            </Field>
          </div>
          <Field label="Postal address" hint="Shown in the footer of every email, next to the unsubscribe link.">
            <Textarea rows={3} value={addr} onChange={(e) => setAddr(e.target.value)} placeholder="Company name, street, city, postcode, country" />
          </Field>
        </fieldset>
        <div className="flex items-center justify-end gap-3">
          {touched && invalid ? <span className="mr-auto text-[12.5px] text-muted">{invalid}</span> : null}
          <Button variant="primary" loading={save.isPending} disabledReason={reason ?? invalid ?? (dirty ? null : "No changes to save")} onClick={() => save.mutate(undefined)}>
            Save settings
          </Button>
        </div>
      </div>
    </Card>
  );
}
