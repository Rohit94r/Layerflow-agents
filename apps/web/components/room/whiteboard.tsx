"use client";

// The wall whiteboard: the run's steps (or an agent's sub-steps) with tick boxes and a progress bar.
import type { ReactNode } from "react";
import s from "./room.module.css";

export interface BoardRow {
  key: string;
  label: string;
  status: string; // pending | running | succeeded | failed | skipped | off | awaiting_approval
}

const MARK: Record<string, string> = { succeeded: "✓", failed: "!", awaiting_approval: "…", running: "", off: "–", skipped: "–" };

export function Whiteboard({ title, rows, footer }: { title: ReactNode; rows: BoardRow[]; footer?: ReactNode }) {
  const counted = rows.filter((r) => r.status !== "off");
  const done = counted.filter((r) => r.status === "succeeded" || r.status === "skipped").length;
  const pct = counted.length ? Math.round((done / counted.length) * 100) : 0;
  return (
    <div className={s.board}>
      <p className={s.boardTitle}>{title}</p>
      {rows.length ? (
        <ol className={s.boardList}>
          {rows.map((r) => (
            <li key={r.key} className={s.boardRow} data-status={r.status}>
              <span className={s.tick} aria-hidden>
                {MARK[r.status] ?? ""}
              </span>
              <span title={r.label}>{r.label}</span>
            </li>
          ))}
        </ol>
      ) : (
        <p style={{ fontSize: 12, opacity: 0.7, margin: 0 }}>Nothing on the board yet.</p>
      )}
      <div className={s.progress} role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} aria-label="Progress">
        <div className={s.progressFill} style={{ width: `${pct}%` }} />
      </div>
      {footer ? <div style={{ marginTop: 8, fontSize: 11.5, opacity: 0.8 }}>{footer}</div> : null}
    </div>
  );
}
