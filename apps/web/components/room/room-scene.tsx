"use client";

// The office: a wall (window, whiteboard, approval bell) over a floor of desks, an optional lead desk at the front,
// a printer in the corner and the paper that flies between desks on a real hand-off.
import { useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { ApprovalBell, Printer, RoomWindow } from "./decor";
import { Desk } from "./desk";
import type { DeskView } from "./room-state";
import s from "./room.module.css";
import { Whiteboard, type BoardRow } from "./whiteboard";

export interface RoomSceneProps {
  boardTitle: ReactNode;
  boardRows: BoardRow[];
  boardFooter?: ReactNode;
  desks: DeskView[];
  lead?: DeskView | null;
  leadHref?: string;
  hrefFor?: (key: string) => string | undefined;
  waiting: boolean;
  waitingLabel?: string;
  printing: boolean;
  flight: { id: number; from: string; to: string } | null;
  banner?: ReactNode;
  emptyFloor?: ReactNode;
  className?: string;
}

interface PaperPos {
  id: number;
  x: number;
  y: number;
  dx: number;
  dy: number;
}

export function RoomScene({
  boardTitle,
  boardRows,
  boardFooter,
  desks,
  lead,
  leadHref,
  hrefFor,
  waiting,
  waitingLabel,
  printing,
  flight,
  banner,
  emptyFloor,
  className,
}: RoomSceneProps) {
  const scene = useRef<HTMLDivElement>(null);
  const refs = useRef(new Map<string, HTMLElement>());
  const [paper, setPaper] = useState<PaperPos | null>(null);

  const register = (key: string, el: HTMLElement | null) => {
    if (el) refs.current.set(key, el);
    else refs.current.delete(key);
  };

  useLayoutEffect(() => {
    if (!flight) {
      setPaper(null);
      return;
    }
    const root = scene.current;
    const from = refs.current.get(flight.from) ?? (lead ? refs.current.get(lead.key) : undefined);
    const to = refs.current.get(flight.to) ?? (lead ? refs.current.get(lead.key) : undefined);
    if (!root || !from || !to || from === to) {
      setPaper(null);
      return;
    }
    const r = root.getBoundingClientRect();
    const a = from.getBoundingClientRect();
    const b = to.getBoundingClientRect();
    const x = a.left - r.left + a.width / 2;
    const y = a.top - r.top + a.height * 0.55;
    setPaper({ id: flight.id, x, y, dx: b.left - a.left + (b.width - a.width) / 2, dy: b.top - a.top + (b.height - a.height) * 0.55 });
  }, [flight, lead]);

  return (
    <div ref={scene} className={`${s.scene} ${className ?? ""}`}>
      <div className={s.wall}>
        <RoomWindow />
        <Whiteboard title={boardTitle} rows={boardRows} footer={boardFooter} />
        <div className={s.wallSide}>
          <ApprovalBell on={waiting} label={waitingLabel} />
        </div>
      </div>
      <div className={s.floor}>
        {banner}
        {desks.length ? (
          <div className={s.floorGrid}>
            {desks.map((d) => (
              <Desk key={d.key} desk={d} href={hrefFor?.(d.key)} registerRef={register} />
            ))}
          </div>
        ) : (
          emptyFloor ?? null
        )}
        {lead ? (
          <div className={s.leadRow}>
            <div style={{ display: "flex", flexDirection: "column", alignItems: "center" }}>
              <span className={s.leadLabel}>Lead agent</span>
              <Desk desk={lead} lead href={leadHref} registerRef={register} />
            </div>
          </div>
        ) : null}
        <Printer printing={printing} />
      </div>
      {paper ? (
        <div
          key={paper.id}
          className={s.paper}
          style={{ left: paper.x, top: paper.y, "--dx": `${paper.dx}px`, "--dy": `${paper.dy}px` } as CSSProperties}
          aria-hidden
        />
      ) : null}
    </div>
  );
}
