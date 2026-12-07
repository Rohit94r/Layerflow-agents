"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, ChevronRight, CircleCheck, Hand, Mail, FileText, Workflow } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { ConfigForm, defaultsFor, missingRequired } from "@/components/platform/config-form";
import { AgentGlyph, Empty, categoryOf, iconFor, usePermissions } from "@/components/platform/kit";
import { Badge, Button, Dialog, ErrorState, PageHeader, Skeleton, cn } from "@/components/ui";
import { get, post } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import type { Room, RoomInstallResult } from "@/lib/platform-types";

export default function RoomsPage() {
  const q = useQuery({ queryKey: ["rooms"], queryFn: () => get<{ items: Room[] }>("/rooms") });
  const [installing, setInstalling] = useState<Room | null>(null);
  const [done, setDone] = useState<RoomInstallResult | null>(null);

  return (
    <div className="mx-auto max-w-[1100px]">
      <PageHeader title="Rooms" subtitle="A room is a ready-made team of agents and workflows for one job. Install one and your workspace starts working." />
      {q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : null}
      {q.isPending ? (
        <div className="grid gap-5 lg:grid-cols-2">
          {Array.from({ length: 2 }).map((_, i) => (
            <Skeleton key={i} className="h-[420px] rounded-xl" />
          ))}
        </div>
      ) : null}
      {q.data && !q.data.items.length ? <Empty title="No rooms available" body="This platform has no rooms configured." /> : null}

      {done ? <SetupChecklist result={done} onClose={() => setDone(null)} /> : null}

      <div className="grid gap-5 lg:grid-cols-2">
        {q.data?.items.map((r) => (
          <RoomCard key={r.key} room={r} onInstall={() => setInstalling(r)} />
        ))}
      </div>

      <InstallDialog
        room={installing}
        onClose={() => setInstalling(null)}
        onDone={(res) => {
          setInstalling(null);
          setDone(res);
        }}
      />
    </div>
  );
}

function RoomCard({ room, onInstall }: { room: Room; onInstall: () => void }) {
  const perms = usePermissions();
  const Icon = iconFor(room.icon);
  const inst = room.installed;
  const isLeads = room.key === "leads";
  return (
    <div className={cn("flex flex-col rounded-xl border bg-surface p-5 shadow-sm", inst ? "border-accent/40" : "border-line")}>
      <div className="flex items-start gap-3">
        <span className="flex size-11 shrink-0 items-center justify-center rounded-xl bg-accent-soft text-accent">
          <Icon className="size-5" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-[16px] font-semibold text-ink">{room.name}</p>
            <span className="text-[11.5px] text-muted">v{room.version}</span>
            {inst ? <Badge tone="ok">Installed</Badge> : null}
            {inst?.upgrade_available ? <Badge tone="warn">Update available</Badge> : null}
          </div>
          <p className="text-[13px] text-ink-2">{room.tagline}</p>
        </div>
      </div>
      <p className="mt-3 text-[13px] leading-relaxed text-ink-2">{room.description}</p>

      <p className="mt-5 mb-2 text-[11px] font-semibold tracking-wider text-muted uppercase">Agents</p>
      <ul className="space-y-2">
        {room.agents.map((a) => (
          <li key={a.name} className="flex items-start gap-2.5">
            <AgentGlyph kind={a.kind} category={categoryOf(a.kind)} size="sm" />
            <span className="min-w-0 text-[12.5px]">
              <span className="font-medium text-ink">{a.name}</span>
              <span className="text-ink-2"> · {a.description}</span>
            </span>
          </li>
        ))}
      </ul>

      <p className="mt-5 mb-2 text-[11px] font-semibold tracking-wider text-muted uppercase">Workflows</p>
      <ul className="space-y-2">
        {room.pipelines.map((p) => (
          <li key={p.name} className="rounded-lg bg-surface-2/70 px-3 py-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[13px] font-medium text-ink">{p.name}</span>
              <Badge tone="neutral">{p.trigger}</Badge>
              {p.require_approval ? (
                <Badge tone="warn">
                  <Hand className="mr-1 inline size-3" />
                  Needs approval
                </Badge>
              ) : null}
            </div>
            {p.description ? <p className="mt-0.5 text-[12px] text-ink-2">{p.description}</p> : null}
            {p.steps.length ? (
              <p className="mt-1 flex flex-wrap items-center gap-0.5 text-[11.5px] text-muted">
                {p.steps.map((s, i) => (
                  <span key={i} className="inline-flex items-center gap-0.5">
                    {i > 0 ? <ChevronRight className="size-3" /> : null}
                    {s}
                  </span>
                ))}
              </p>
            ) : null}
          </li>
        ))}
      </ul>
      {room.datasets.length ? <p className="mt-3 text-[12px] text-muted">Saves to datasets: {room.datasets.join(", ")}</p> : null}

      <div className="mt-auto flex flex-wrap items-center gap-2 border-t border-line pt-4">
        {inst ? (
          <>
            <span className="mr-auto text-[12px] text-muted">
              v{inst.version} installed {dateTime(inst.at)}
            </span>
            <Link href="/pipelines" className="text-[12.5px] font-medium text-accent hover:underline">
              Workflows
            </Link>
            <Link href={isLeads ? "/outreach" : "/content"} className="inline-flex items-center gap-1 text-[12.5px] font-medium text-accent hover:underline">
              {isLeads ? <Mail className="size-3.5" /> : <FileText className="size-3.5" />}
              {isLeads ? "Outreach" : "Content"}
            </Link>
            <Button onClick={onInstall} disabledReason={perms.reason("agents.manage")}>
              {inst.upgrade_available ? "Update / top up" : "Re-install / top up"}
            </Button>
          </>
        ) : (
          <Button variant="primary" className="ml-auto" icon={<Workflow className="size-3.5" />} onClick={onInstall} disabledReason={perms.reason("agents.manage")}>
            Install {room.name}
          </Button>
        )}
      </div>
    </div>
  );
}

function InstallDialog({ room, onClose, onDone }: { room: Room | null; onClose: () => void; onDone: (r: RoomInstallResult) => void }) {
  return room ? <InstallForm key={room.key} room={room} onClose={onClose} onDone={onDone} /> : null;
}

function InstallForm({ room, onClose, onDone }: { room: Room; onClose: () => void; onDone: (r: RoomInstallResult) => void }) {
  const [inputs, setInputs] = useState<Record<string, unknown>>(() => defaultsFor(room.inputs));
  const missing = missingRequired(room.inputs, inputs);
  const install = useAction((body: Record<string, unknown>) => post<RoomInstallResult>(`/rooms/${room.key}/install`, { inputs: body }), {
    success: (r) => `${room.name} installed: ${r.created.agents} agents, ${r.created.pipelines} workflows, ${r.created.datasets} datasets${r.skipped.length ? ` (${r.skipped.length} already existed)` : ""}`,
    error: "Couldn't install the room",
    invalidate: [["rooms"], ["agents"], ["pipelines"], ["datasets"], ["catalog"], ["me"]],
    onSuccess: onDone,
  });
  return (
    <Dialog
      open
      onClose={onClose}
      size="lg"
      title={`${room.installed ? "Re-install" : "Install"} ${room.name}`}
      description={room.installed ? "Safe to repeat: existing agents, workflows and datasets are never overwritten; missing ones are added." : "Tell the room about your business. You can change everything later."}
      footer={
        <Button variant="primary" loading={install.isPending} disabledReason={missing.length ? `Fill in: ${missing.join(", ")}` : null} onClick={() => install.mutate(inputs)}>
          {room.installed ? "Re-install" : "Install"} <ArrowRight className="size-3.5" />
        </Button>
      }
    >
      {room.inputs.length ? <ConfigForm schema={room.inputs} value={inputs} onChange={setInputs} disabled={install.isPending} /> : <p className="text-[13px] text-ink-2">No questions: this room installs as is.</p>}
    </Dialog>
  );
}

function SetupChecklist({ result, onClose }: { result: RoomInstallResult; onClose: () => void }) {
  const { room, created, skipped } = result;
  return (
    <div className="mb-6 rounded-xl border border-ok/30 bg-ok-soft/40 p-5">
      <div className="flex items-start gap-3">
        <CircleCheck className="mt-0.5 size-5 shrink-0 text-ok" />
        <div className="min-w-0 flex-1">
          <p className="text-[14.5px] font-semibold text-ink">{room.name} is installed</p>
          <p className="text-[12.5px] text-ink-2">
            Added {created.agents} agents, {created.pipelines} workflows and {created.datasets} datasets
            {skipped.length ? `; ${skipped.length} already existed and were left alone` : ""}.
          </p>
          {room.key === "leads" ? <p className="mt-1 text-[12.5px] text-warn">Lead Room workflows start switched off. Finish the checklist below, then turn them on in Workflows.</p> : null}
        </div>
        <button type="button" onClick={onClose} className="text-[12px] text-muted hover:text-ink">
          Dismiss
        </button>
      </div>
      {room.setup.length ? (
        <ol className="mt-4 space-y-2">
          {room.setup.map((s, i) => (
            <li key={i} className="flex items-start gap-3 rounded-lg border border-line bg-surface px-3.5 py-2.5">
              <span className="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full bg-surface-2 text-[11px] font-semibold text-ink-2">{i + 1}</span>
              <div className="min-w-0 flex-1">
                <p className="text-[13px] font-medium text-ink">{s.title}</p>
                <p className="text-[12.5px] text-ink-2">{s.detail}</p>
              </div>
              {s.link ? (
                <Link href={s.link} className="inline-flex shrink-0 items-center gap-1 text-[12.5px] font-medium text-accent hover:underline">
                  Open
                  <ArrowRight className="size-3.5" />
                </Link>
              ) : null}
            </li>
          ))}
        </ol>
      ) : null}
    </div>
  );
}
