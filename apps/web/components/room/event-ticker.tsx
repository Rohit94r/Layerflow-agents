"use client";

// Live ticker: the run's real execution events, newest first, each as one plain-language sentence.
import type { RoomEvent } from "@/lib/aentazo-types";
import { dateTime } from "@/lib/format";
import { describeEvent, type PlainEvent, type Tone } from "./room-state";
import s from "./room.module.css";

const TONE_CLASS: Record<Tone, string> = {
  info: "text-ink",
  ok: "text-ok",
  warn: "text-warn",
  bad: "text-bad",
  muted: "text-ink-2",
};

export function plainEvents(events: RoomEvent[], filter?: (e: RoomEvent) => boolean, limit = 40): PlainEvent[] {
  const out: PlainEvent[] = [];
  for (let i = events.length - 1; i >= 0 && out.length < limit; i -= 1) {
    const e = events[i];
    if (filter && !filter(e)) continue;
    const p = describeEvent(e);
    if (p) out.push(p);
  }
  return out;
}

export function EventTicker({ events, filter, limit = 40, empty }: { events: RoomEvent[]; filter?: (e: RoomEvent) => boolean; limit?: number; empty?: string }) {
  const rows = plainEvents(events, filter, limit);
  if (!rows.length) return <p className="px-4 py-6 text-center text-[12.5px] text-muted">{empty ?? "Nothing has happened in this run yet."}</p>;
  return (
    <ol className={s.ticker} aria-live="polite">
      {rows.map((r) => (
        <li key={r.id} className={s.tickerRow}>
          <time className={s.tickerTime} dateTime={r.at} title={dateTime(r.at, "d MMM yyyy, HH:mm:ss")}>
            {dateTime(r.at, "HH:mm:ss")}
          </time>
          <div className="min-w-0">
            <p className="truncate text-[11.5px] text-muted">
              {r.substep ? <span className="mr-1.5 font-mono text-ink-2">{r.substep}</span> : null}
              {r.who}
            </p>
            <p className={`text-[12.5px] ${TONE_CLASS[r.tone]}`}>{r.text}</p>
          </div>
        </li>
      ))}
    </ol>
  );
}
