"use client";

// One desk in a room: chair, the agent at work, a desk with keyboard and a monitor whose screen mirrors the state,
// the plain-language bubble above and the name plate below.
import Link from "next/link";
import { useId, type ReactNode } from "react";
import type { CharacterState } from "@/lib/aentazo-types";
import { Bubble } from "./bubble";
import { FigureArms, FigureBadges, FigureBody } from "./character";
import { STATE_LABEL, type DeskView, type Tone } from "./room-state";
import s from "./room.module.css";

const SCREEN_FILL: Record<CharacterState, string> = {
  idle: "#273041",
  working: "#1d2736",
  thinking: "#1f2440",
  tool: "#1d2736",
  waiting: "#3a2d0c",
  done: "#0f2a1d",
  failed: "#2f1313",
  off: "#111418",
  not_installed: "#111418",
};

function Screen({ state, clipId }: { state: CharacterState; clipId: string }) {
  return (
    <g>
      <rect x="111" y="86" width="6" height="8" style={{ fill: "var(--line-strong)" }} />
      <rect x="104" y="92" width="20" height="3" rx="1.5" style={{ fill: "var(--line-strong)" }} />
      <rect x="94" y="59" width="40" height="29" rx="3" fill="#20242c" />
      <rect className={s.screen} x="97" y="62" width="34" height="23" rx="1.5" fill={SCREEN_FILL[state]} />
      <clipPath id={clipId}>
        <rect x="97" y="62" width="34" height="23" rx="1.5" />
      </clipPath>
      <g clipPath={`url(#${clipId})`}>
        {state === "working" || state === "tool" ? (
          <g className={s.screenLines}>
            {[0, 1, 2, 3, 4, 5, 6, 7].map((i) => (
              <rect key={i} x="100" y={65 + i * 6} width={[22, 16, 26, 12, 20, 24, 14, 18][i]} height="2" rx="1" fill={i % 3 === 0 ? "#7dd3fc" : "#94a3b8"} />
            ))}
          </g>
        ) : null}
        {state === "thinking" ? (
          <g>
            <circle className={s.screenDot1} cx="107" cy="73.5" r="2" fill="#c4b5fd" />
            <circle className={s.screenDot2} cx="114" cy="73.5" r="2" fill="#c4b5fd" />
            <circle className={s.screenDot3} cx="121" cy="73.5" r="2" fill="#c4b5fd" />
          </g>
        ) : null}
        {state === "idle" ? (
          <g>
            <rect x="100" y="66" width="14" height="2" rx="1" fill="#64748b" />
            <rect className={s.cursor} x="100" y="71" width="5" height="2" rx="1" fill="#94a3b8" />
          </g>
        ) : null}
        {state === "waiting" ? (
          <g>
            <circle cx="114" cy="73.5" r="7" fill="none" stroke="#f5b454" strokeWidth="1.6" />
            <path d="M114 69.5 v4.5" stroke="#f5b454" strokeWidth="1.8" strokeLinecap="round" />
            <circle cx="114" cy="77" r="1" fill="#f5b454" />
          </g>
        ) : null}
        {state === "done" ? (
          <path d="M108 74 l4 4 8 -8" fill="none" stroke="#4ade80" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
        ) : null}
        {state === "failed" ? (
          <path d="M109.5 69 l9 9 M118.5 69 l-9 9" fill="none" stroke="#f87171" strokeWidth="2" strokeLinecap="round" />
        ) : null}
      </g>
    </g>
  );
}

/** The workstation drawing (one SVG so the layering chair → agent → desk → hands → monitor is exact). */
export function DeskArt({ state, color, accessory, seed, label }: { state: CharacterState; color: string; accessory: DeskView["accessory"]; seed: string; label: string }) {
  const clipId = `scr${useId().replace(/[^a-zA-Z0-9_-]/g, "")}`;
  return (
    <svg className={`${s.char} ${s.deskSvg}`} data-state={state} viewBox="14 0 132 140" role="img" aria-label={`${label}: ${STATE_LABEL[state]}`}>
      <ellipse cx="80" cy="133" rx="60" ry="5" style={{ fill: "var(--line)" }} opacity="0.7" />
      <rect x="48" y="50" width="44" height="50" rx="12" style={{ fill: "var(--surface-3)", stroke: "var(--line-strong)" }} />
      <FigureBody color={color} accessory={accessory} seed={seed} />
      <rect x="20" y="94" width="120" height="8" rx="3" style={{ fill: "color-mix(in oklab, #c49a6c 62%, var(--surface))" }} />
      <rect x="26" y="102" width="108" height="27" rx="2" style={{ fill: "color-mix(in oklab, #a77d52 55%, var(--surface))" }} />
      <rect x="30" y="109" width="40" height="2" rx="1" fill="rgb(0 0 0 / 0.08)" />
      <rect x="55" y="89" width="31" height="5" rx="1.5" style={{ fill: "var(--surface)", stroke: "var(--line-strong)" }} strokeWidth="0.8" />
      <g>
        <rect x="27" y="83" width="9" height="11" rx="2" style={{ fill: "var(--surface)", stroke: "var(--line-strong)" }} strokeWidth="0.8" />
        <path d="M36 86 h2 a2.5 2.5 0 0 1 0 5 h-2" fill="none" style={{ stroke: "var(--line-strong)" }} strokeWidth="0.8" />
      </g>
      <FigureArms color={color} seed={seed} />
      <Screen state={state} clipId={clipId} />
      <FigureBadges />
    </svg>
  );
}

const TONE: Partial<Record<CharacterState, Tone>> = { waiting: "warn", failed: "bad", done: "ok", off: "muted", not_installed: "muted" };

export function Desk({
  desk,
  href,
  lead,
  registerRef,
  footer,
}: {
  desk: DeskView;
  href?: string;
  lead?: boolean;
  registerRef?: (key: string, el: HTMLElement | null) => void;
  footer?: ReactNode;
}) {
  const body = (
    <>
      <div className={s.bubbleWrap} aria-live="polite">
        {desk.bubble ? <Bubble text={desk.bubble} tone={TONE[desk.state] ?? "info"} /> : null}
      </div>
      <DeskArt state={desk.state} color={desk.color} accessory={desk.accessory} seed={desk.key} label={desk.name} />
      <div className={s.plate}>
        <span className={s.plateName} title={desk.plain || desk.name}>
          {desk.name}
        </span>
        <span className={s.plateMeta}>
          <span className={s.stateDot} data-state={desk.state} aria-hidden />
          {desk.path ? <span className={s.path}>{desk.path}</span> : null}
          <span>{STATE_LABEL[desk.state]}</span>
        </span>
        {footer}
      </div>
    </>
  );
  const cls = `${s.slot} ${lead ? s.slotLead : ""} ${href ? s.slotLink : ""}`;
  const ref = (el: HTMLElement | null) => registerRef?.(desk.key, el);
  return href ? (
    <Link href={href} className={cls} ref={ref} aria-label={`${desk.name}: ${STATE_LABEL[desk.state]}. Open its room.`}>
      {body}
    </Link>
  ) : (
    <div className={cls} ref={ref}>
      {body}
    </div>
  );
}
