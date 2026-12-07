"use client";

// Minimal room furniture: a window with a skyline, the approval bell, and the printer that prints when content is
// saved or published (driven by real tool results).
import { Bell, BellOff } from "lucide-react";
import s from "./room.module.css";

export function RoomWindow() {
  return (
    <div className={s.window} aria-hidden>
      <svg viewBox="0 0 120 46" preserveAspectRatio="none">
        <path d="M0 46 V30 h10 V22 h12 V32 h9 V16 h14 V28 h8 V20 h12 V34 h10 V24 h14 V30 h11 V46 Z" style={{ fill: "var(--line-strong)" }} opacity="0.55" />
        <path d="M0 46 V36 h16 V30 h10 V38 h18 V32 h12 V40 h20 V34 h14 V38 h30 V46 Z" style={{ fill: "var(--line-strong)" }} opacity="0.8" />
      </svg>
    </div>
  );
}

export function ApprovalBell({ on, label }: { on: boolean; label?: string }) {
  return (
    <span className={s.bellBox} data-on={on ? "true" : "false"} role="status">
      {on ? <Bell className={`${s.bellIcon} size-3.5`} aria-hidden /> : <BellOff className="size-3.5" aria-hidden />}
      {label ?? (on ? "Waiting for you" : "Nothing waiting")}
    </span>
  );
}

export function Printer({ printing }: { printing: boolean }) {
  return (
    <svg className={s.printer} data-printing={printing ? "true" : "false"} viewBox="0 0 64 52" aria-hidden>
      <rect x="14" y="2" width="36" height="14" rx="2" style={{ fill: "var(--surface)", stroke: "var(--line-strong)" }} />
      <rect x="4" y="14" width="56" height="24" rx="5" style={{ fill: "var(--surface-3)", stroke: "var(--line-strong)" }} />
      <circle cx="50" cy="22" r="2" style={{ fill: printing ? "var(--ok)" : "var(--line-strong)" }} />
      <rect x="12" y="30" width="40" height="3" rx="1.5" style={{ fill: "var(--ink-2)" }} opacity="0.5" />
      <g className={s.printPaper}>
        <rect x="16" y="32" width="32" height="18" rx="1" style={{ fill: "var(--surface)", stroke: "var(--line-strong)" }} />
        <rect x="20" y="37" width="20" height="1.6" rx="0.8" style={{ fill: "var(--line-strong)" }} />
        <rect x="20" y="41" width="24" height="1.6" rx="0.8" style={{ fill: "var(--line-strong)" }} />
        <rect x="20" y="45" width="14" height="1.6" rx="0.8" style={{ fill: "var(--line-strong)" }} />
      </g>
    </svg>
  );
}
