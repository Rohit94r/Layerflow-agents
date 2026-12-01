"use client";

// An original, simple cartoon office worker in inline SVG. The look comes from the agent's manifest avatar (colour +
// accessory); the motion comes from `state`, which room-state.ts derives from real run events.
import type { Accessory, CharacterState } from "@/lib/aentazo-types";
import { STATE_LABEL } from "./room-state";
import { hairFor, safeColor, shade, skinFor } from "./palette";
import s from "./room.module.css";

const INK = "#1f2430";

export interface FigureLook {
  color: string;
  accessory: Accessory;
  seed: string;
}

function AccessoryShape({ accessory, color }: { accessory: Accessory; color: string }) {
  const dark = shade(color, -0.35);
  switch (accessory) {
    case "glasses":
      return (
        <g>
          <circle cx="64" cy="48" r="4.6" fill="rgb(255 255 255 / 0.25)" stroke={INK} strokeWidth="1.4" />
          <circle cx="76" cy="48" r="4.6" fill="rgb(255 255 255 / 0.25)" stroke={INK} strokeWidth="1.4" />
          <path d="M68.6 48 h2.8" stroke={INK} strokeWidth="1.4" strokeLinecap="round" />
        </g>
      );
    case "headset":
      return (
        <g>
          <path d="M52.5 47 C52 29 88 29 87.5 47" fill="none" stroke="#374151" strokeWidth="2.6" strokeLinecap="round" />
          <rect x="49" y="43" width="6" height="10" rx="3" fill="#374151" />
          <rect x="85" y="43" width="6" height="10" rx="3" fill="#374151" />
          <path d="M52 52 C54 60 60 62 65.5 61" fill="none" stroke="#374151" strokeWidth="1.5" strokeLinecap="round" />
          <circle cx="66" cy="61" r="1.8" fill="#374151" />
        </g>
      );
    case "cap":
      return (
        <g>
          <path d="M53 41 C53 27 87 27 87 41 Z" fill={dark} />
          <path d="M70 38.5 C80 37.5 92 38.5 98 41.5 C90 42.6 80 42 70 41.8 Z" fill={shade(color, -0.5)} />
          <circle cx="70" cy="29" r="1.6" fill={shade(color, -0.55)} />
        </g>
      );
    case "bow":
      return (
        <g>
          <path d="M59 31 L50.5 26 L51.5 36 Z" fill="#e0607e" />
          <path d="M59 31 L67 25.5 L66.5 36 Z" fill="#e0607e" />
          <circle cx="59" cy="31" r="2.4" fill="#c2405f" />
        </g>
      );
    case "antenna":
      return (
        <g>
          <path d="M70 30 V18" stroke="#4b5160" strokeWidth="1.6" strokeLinecap="round" />
          <circle className={s.antennaBall} cx="70" cy="15.5" r="3.2" fill={color} stroke={dark} strokeWidth="1" />
        </g>
      );
    case "beanie":
      return (
        <g>
          <path d="M52.6 42 C52 27 88 27 87.4 42 Z" fill={dark} />
          <rect x="52" y="38.5" width="36" height="5.5" rx="2.75" fill={shade(color, -0.5)} />
          <circle cx="70" cy="26.5" r="3.6" fill={shade(color, 0.35)} />
        </g>
      );
    case "visor":
      return (
        <g>
          <rect x="55.5" y="43.5" width="29" height="9" rx="4.5" fill="#38bdf8" fillOpacity="0.5" stroke="#0e7490" strokeWidth="0.9" />
        </g>
      );
    default:
      return null;
  }
}

/** Head + torso (behind the desk). */
export function FigureBody({ color, accessory, seed }: FigureLook) {
  const c = safeColor(color);
  const skin = skinFor(seed);
  const hair = hairFor(seed);
  const showHair = accessory !== "cap" && accessory !== "beanie";
  return (
    <g className={s.figure}>
      <path d="M51 101 C51 80 56 70 70 70 C84 70 89 80 89 101 Z" fill={c} />
      <path d="M64 71 L70 79 L76 71" fill="none" stroke="rgb(255 255 255 / 0.75)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
      <rect x="66" y="61" width="8" height="10" rx="3" fill={skin} />
      <g className={s.head}>
        <circle cx="53" cy="48" r="3.3" fill={skin} />
        <circle cx="87" cy="48" r="3.3" fill={skin} />
        <circle cx="70" cy="46" r="17" fill={skin} />
        {showHair ? <path d="M53 45 C53 31 61 27.5 70 27.5 C80 27.5 87.2 32 87 44 C83 38 77 36.5 70 37.2 C63 36.6 57 39 53 45 Z" fill={hair} /> : null}
        <g className={s.eyes}>
          <ellipse cx="64" cy="48" rx="1.9" ry="2.3" fill={INK} />
          <ellipse cx="76" cy="48" rx="1.9" ry="2.3" fill={INK} />
        </g>
        <circle cx="59.5" cy="53.5" r="2.6" fill="#f29a9a" fillOpacity="0.35" />
        <circle cx="80.5" cy="53.5" r="2.6" fill="#f29a9a" fillOpacity="0.35" />
        <path className={s.mouthIdle} d="M66.5 55.5 Q70 58 73.5 55.5" fill="none" stroke={INK} strokeWidth="1.6" strokeLinecap="round" />
        <path className={s.mouthHappy} d="M65 54.5 Q70 60.5 75 54.5" fill="none" stroke={INK} strokeWidth="1.7" strokeLinecap="round" />
        <path className={s.mouthSad} d="M66.5 57.5 Q70 54.5 73.5 57.5" fill="none" stroke={INK} strokeWidth="1.6" strokeLinecap="round" />
        <ellipse className={s.mouthO} cx="71.5" cy="56.2" rx="1.6" ry="1.9" fill={INK} />
        <AccessoryShape accessory={accessory} color={c} />
      </g>
    </g>
  );
}

/** Arms (drawn over the desk edge so the hands rest on the keyboard). */
export function FigureArms({ color, seed }: { color: string; seed: string }) {
  const c = safeColor(color);
  const skin = skinFor(seed);
  return (
    <g className={s.arms}>
      <g className={s.armL}>
        <path d="M58 75 C51.5 84 55.5 91 62.5 93" fill="none" stroke={c} strokeWidth="7" strokeLinecap="round" />
        <circle cx="63.5" cy="93" r="3.3" fill={skin} />
      </g>
      <g className={s.armR}>
        <path d="M82 75 C88.5 84 84.5 91 77.5 93" fill="none" stroke={c} strokeWidth="7" strokeLinecap="round" />
        <circle cx="76.5" cy="93" r="3.3" fill={skin} />
      </g>
    </g>
  );
}

/** State badges around the head (only the one matching the state is displayed, by CSS). */
export function FigureBadges() {
  return (
    <g>
      <g className={`${s.badge} ${s.badgeThink}`}>
        <circle cx="50" cy="27" r="1.8" style={{ fill: "var(--surface)", stroke: "var(--line-strong)" }} />
        <circle cx="45" cy="21" r="2.8" style={{ fill: "var(--surface)", stroke: "var(--line-strong)" }} />
        <ellipse cx="33" cy="11" rx="13" ry="8.5" style={{ fill: "var(--surface)", stroke: "var(--line-strong)" }} />
        <circle className={s.dot1} cx="27.5" cy="11" r="1.7" style={{ fill: "var(--ink-2)" }} />
        <circle className={s.dot2} cx="33" cy="11" r="1.7" style={{ fill: "var(--ink-2)" }} />
        <circle className={s.dot3} cx="38.5" cy="11" r="1.7" style={{ fill: "var(--ink-2)" }} />
      </g>
      <g className={`${s.badge} ${s.badgeTool}`}>
        <circle cx="99" cy="16" r="10" style={{ fill: "var(--surface)", stroke: "var(--line-strong)" }} />
        <path
          d="M101.8 11.6 a3.6 3.6 0 0 0 -4.4 4.5 l-4.2 4.2 a1.3 1.3 0 0 0 1.8 1.8 l4.2 -4.2 a3.6 3.6 0 0 0 4.5 -4.4 l-2.1 2.1 -1.9 -0.4 -0.4 -1.9 z"
          style={{ fill: "var(--accent)" }}
        />
      </g>
      <g className={`${s.badge} ${s.badgeBell}`}>
        <g className={s.bell}>
          <path d="M102 9 C97 9 95.5 13 95.5 17 L94 21 H110 L108.5 17 C108.5 13 107 9 102 9 Z" style={{ fill: "var(--warn)" }} />
          <circle cx="102" cy="22.5" r="1.8" style={{ fill: "var(--warn)" }} />
        </g>
      </g>
      <g className={`${s.badge} ${s.badgeDone}`}>
        <circle cx="90" cy="28" r="7.5" style={{ fill: "var(--ok)" }} />
        <path d="M86.6 28.2 l2.4 2.4 4.4 -4.8" fill="none" stroke="#fff" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" />
      </g>
      <g className={`${s.badge} ${s.badgeFail}`}>
        <circle cx="90" cy="28" r="7.5" style={{ fill: "var(--bad)" }} />
        <path d="M90 24 v5" stroke="#fff" strokeWidth="2" strokeLinecap="round" />
        <circle cx="90" cy="32" r="1.1" fill="#fff" />
      </g>
      <g className={`${s.badge} ${s.badgeSleep}`}>
        <text className={s.zz} x="88" y="28" fontSize="9" fontWeight="700" style={{ fill: "var(--muted)" }}>
          z
        </text>
        <text className={s.zz} x="94" y="20" fontSize="7" fontWeight="700" style={{ fill: "var(--muted)", animationDelay: "0.9s" }}>
          z
        </text>
      </g>
    </g>
  );
}

/** A standalone character (no desk) for previews, lists and the harness tab. */
export function Character({
  state,
  color,
  accessory,
  seed,
  size = 56,
  label,
  className,
}: {
  state: CharacterState;
  color: string;
  accessory: Accessory;
  seed?: string;
  size?: number;
  label?: string;
  className?: string;
}) {
  const key = seed ?? color;
  return (
    <svg
      className={`${s.char} ${className ?? ""}`}
      data-state={state}
      viewBox="22 0 96 106"
      width={size}
      height={Math.round((size * 106) / 96)}
      role="img"
      aria-label={`${label ?? "Agent"}: ${STATE_LABEL[state]}`}
    >
      <FigureBody color={color} accessory={accessory} seed={key} />
      <FigureArms color={color} seed={key} />
      <FigureBadges />
    </svg>
  );
}
