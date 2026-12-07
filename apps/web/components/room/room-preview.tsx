"use client";

// Compact room card for the Home page and lists: the team's characters on a mini floor (state from the real agent
// summaries), live counts, tagline and a link into the room.
import { ArrowRight } from "lucide-react";
import Link from "next/link";
import type { CharacterState, TeamAgentSummary, TeamSummary } from "@/lib/aentazo-types";
import { ago } from "@/lib/format";
import { iconFor } from "@/components/platform/kit";
import { Character } from "./character";
import { STATE_LABEL } from "./room-state";
import s from "./room.module.css";

export function summaryState(a: TeamAgentSummary): CharacterState {
  if (!a.agent_id || a.status === "not_installed") return "not_installed";
  switch (a.status) {
    case "running":
      return "working";
    case "awaiting_approval":
      return "waiting";
    case "failed":
      return "failed";
    case "succeeded":
      return "done";
    default:
      return "idle";
  }
}

export function MiniFloor({ team, size = 44, link = true }: { team: TeamSummary; size?: number; link?: boolean }) {
  return (
    <div className={s.mini}>
      {team.agents.map((a) => {
        const st = summaryState(a);
        const inner = (
          <>
            <Character state={st} color={a.avatar.color} accessory={a.avatar.accessory} seed={a.key} size={size} label={a.name} />
            <span className={s.miniName} title={`${a.name} · ${STATE_LABEL[st]}`}>
              {a.name}
            </span>
          </>
        );
        return link ? (
          <Link key={a.key} href={`/teams/${team.key}/${a.key}`} className={`${s.miniChar} ${s.press}`} title={a.plain_language}>
            {inner}
          </Link>
        ) : (
          <div key={a.key} className={s.miniChar} title={a.plain_language}>
            {inner}
          </div>
        );
      })}
    </div>
  );
}

export function RoomPreview({ team }: { team: TeamSummary }) {
  const Icon = iconFor(team.icon);
  const last = team.live.last_run;
  return (
    <div className="flex h-full flex-col rounded-2xl border border-line bg-surface p-4 shadow-sm">
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-center gap-2.5">
          <span className="flex size-9 shrink-0 items-center justify-center rounded-xl text-white" style={{ background: team.color }} aria-hidden>
            <Icon className="size-4.5" />
          </span>
          <div className="min-w-0">
            <p className="truncate text-[14.5px] font-semibold text-ink">{team.name}</p>
            <p className="truncate text-[12px] text-muted">
              {team.activated ? `${team.agents.length} agents` : "Not activated yet"}
              {last ? ` · last run ${ago(last.created_at)}` : ""}
            </p>
          </div>
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1 text-[11.5px]">
          {team.live.running > 0 ? <span className="rounded-full bg-accent-soft px-2 py-0.5 font-medium text-accent">{team.live.running} running</span> : null}
          {team.live.awaiting_approval > 0 ? (
            <span className="rounded-full bg-warn-soft px-2 py-0.5 font-medium text-warn">{team.live.awaiting_approval} need you</span>
          ) : null}
        </div>
      </div>
      <p className="mt-2 line-clamp-2 text-[12.5px] text-ink-2">{team.tagline}</p>
      <div className="mt-2.5">
        <MiniFloor team={team} />
      </div>
      <div className="mt-auto pt-2.5">
        <Link
          href={`/teams/${team.key}`}
          className={`${s.press} inline-flex h-8 items-center gap-1.5 rounded-lg border border-line bg-surface px-3 text-[13px] font-medium text-ink shadow-sm hover:border-line-strong hover:bg-surface-2`}
        >
          {team.activated ? "Enter room" : "See what it does"}
          <ArrowRight className="size-3.5" aria-hidden />
        </Link>
      </div>
    </div>
  );
}
