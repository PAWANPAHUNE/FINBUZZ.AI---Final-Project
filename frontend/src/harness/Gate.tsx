import { useCallback, useEffect, useRef } from "react";
import { wantsStill } from "../land/view";
import { useRoom } from "../lib/useRoom";
import { forge, type Piece } from "../metal/smith";
import styles from "./places.module.css";

const HIGH = 230, OVER = 16, GAP = 34, MOST = 400;

/** The same fence as on the page of the harness: a thread of silver goes through while the gate is
 *  open. When it is closed, the amber of the person stands in
 *  it, and the thread ends before it. `fills`: it takes the room that the page has, but for so much under it. `high`: a small one
 *  without words, for a place that says them itself. */
export function Gate({ open, label, from, at, to, fills, high }: { open: boolean; label?: string; from?: [string, string]; at?: string; to?: [string, string]; fills?: number; high?: number }) {
  const canvas = useRef<HTMLCanvasElement>(null), piece = useRef<Piece | null>(null), holder = useRef<HTMLDivElement>(null);
  const foot = useCallback(() => fills ?? 0, [fills]), { width, tall } = useRoom(holder, foot), height = high ?? (fills && width >= 700 ? Math.round(Math.max(HIGH, Math.min(MOST, tall))) : HIGH);
  const now = useRef({ open, height });
  now.current = { open, height };
  useEffect(() => {
    const el = canvas.current!, still = wantsStill();
    let shut = now.current.open ? 0 : 1;
    piece.current = forge(el, (metal, t, dt) => {
      const { open: is, height: h } = now.current, k = h / HIGH, gap = GAP * k, words = high ? 0 : 14;
      const wide = el.clientWidth - 2 * OVER, y = OVER + h / 2 - words, x = OVER + wide / 2, grow = still ? 1 : 1 - (1 - Math.min(1, t / 0.8)) ** 4;
      shut += ((is ? 0 : 1) - shut) * (still ? 1 : 1 - Math.exp(-dt * 8));
      const bar = (h / 2 - words - gap) / 2;
      for (const way of [-1, 1]) metal.add(x, y + way * (gap + bar), 3.6, { h: bar * grow, corner: 3.6 });
      metal.add(x - wide * 0.34, y, 27 * k * grow);
      const start = x - wide * 0.34, end = x + wide * 0.34, tip = start + (end + (x - gap - end) * shut - start) * grow;
      metal.add((start + tip) / 2, y, Math.max(1, (tip - start) / 2), { h: 3.4 * Math.sqrt(k), corner: 3.4 * Math.sqrt(k) });
      metal.add(tip, y, (18 - 9 * shut) * k * grow);
      if (shut > 0.02) metal.add(x, y, (gap - 8 * k) * shut, { gold: true });
      return !still && (t < 1.2 || Math.abs((is ? 0 : 1) - shut) > 0.004);
    });
    if (!piece.current) el.dataset.plain = "";
    return () => piece.current?.stop();
  }, []);
  useEffect(() => piece.current?.wake(1500), [open, height]);
  return (
    <div ref={holder} className={`${styles.gate} arrive`} style={{ "--n": 6, height }} data-large={height > HIGH || undefined} {...(label ? { role: "img", "aria-label": label } : { "aria-hidden": true })}>
      <canvas ref={canvas} aria-hidden="true" style={{ inset: -OVER, width: `calc(100% + ${2 * OVER}px)`, height: height + 2 * OVER }} />
      {from && <p><b>{from[0]}</b><small>{from[1]}</small></p>}
      {at && <p><b>{at}</b></p>}
      {to && <p><b>{to[0]}</b><small>{to[1]}</small></p>}
    </div>
  );
}
