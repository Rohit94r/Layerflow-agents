"use client";

// Speech bubble with one plain-language sentence. Re-keyed on text so each new message fades in.
import { clip, type Tone } from "./room-state";
import s from "./room.module.css";

export function Bubble({ text, tone = "info" }: { text: string; tone?: Tone }) {
  const t = clip(text);
  return (
    <div key={t} className={s.bubble} data-tone={tone} title={text}>
      {t}
    </div>
  );
}
