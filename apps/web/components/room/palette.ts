// Deterministic look per agent: skin and hair tones from a seed, darker/lighter shades of the avatar colour.

const SKINS = ["#f3d2b6", "#e8b48f", "#d29a6f", "#a86d4a", "#7a4b31", "#f6dccb"];
const HAIRS = ["#2d2a32", "#4a3226", "#1f2937", "#7a4e33", "#3f3f46", "#5b4636"];

export function hash(seed: string): number {
  let h = 2166136261;
  for (let i = 0; i < seed.length; i += 1) {
    h ^= seed.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

export function skinFor(seed: string): string {
  return SKINS[hash(seed) % SKINS.length];
}

export function hairFor(seed: string): string {
  return HAIRS[(hash(seed) >>> 3) % HAIRS.length];
}

function clamp(n: number): number {
  return Math.max(0, Math.min(255, Math.round(n)));
}

/** amount < 0 darkens, > 0 lightens (−1…1). Invalid colours fall back to slate. */
export function shade(hex: string, amount: number): string {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex.trim());
  const v = m ? m[1] : "64748b";
  const r = parseInt(v.slice(0, 2), 16);
  const g = parseInt(v.slice(2, 4), 16);
  const b = parseInt(v.slice(4, 6), 16);
  const t = amount < 0 ? 0 : 255;
  const p = Math.abs(amount);
  const mix = (c: number) => clamp(c + (t - c) * p);
  return `#${[mix(r), mix(g), mix(b)].map((c) => c.toString(16).padStart(2, "0")).join("")}`;
}

export function safeColor(hex: string | null | undefined): string {
  return hex && /^#[0-9a-f]{6}$/i.test(hex) ? hex : "#64748b";
}
