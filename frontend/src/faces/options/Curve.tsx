import { useId, type KeyboardEvent, type PointerEvent } from "react";
import s from "./face.module.css";
import type { Curve as Read, Way } from "./read";

/** The line between the answer's points, the loss side and the gain side, and a drop to pull along it.
 *  What the price means stands beside the drop. */
export function Curve({ curve, way, at, pick }: { curve: Read; way: Way; at: number; pick: (i: number) => void }) {
  const id = useId();
  const { points, faint } = curve;
  const values = points.map((p) => p.values[way.series]!.value);
  const shown = faint >= 0 ? [...values, ...points.map((p) => p.values[faint]!.value)] : values;
  const high = Math.max(...shown, 0), low = Math.min(...shown, 0), pad = (high - low || 1) * 0.12;
  const first = points[0]!.price, span = points.at(-1)!.price - first || 1;
  const x = (price: number) => ((price - first) / span) * 100;
  const y = (v: number) => ((high + pad - v) / (high - low + 2 * pad)) * 100;
  const path = (series: number) => "M " + points.map((p) => `${x(p.price)},${y(p.values[series]!.value)}`).join(" L ");
  const area = `${path(way.series)} L 100,${y(0)} L 0,${y(0)} Z`;
  const now = points[at]!, { value, text } = now.values[way.series]!;
  const left = x(now.price), top = y(value), zero = y(0);

  const pull = (e: PointerEvent<HTMLDivElement>) => {
    if (e.type === "pointermove" && e.pointerType === "mouse" && e.buttons === 0) return;
    const box = e.currentTarget.getBoundingClientRect();
    const price = first + ((e.clientX - box.left) / box.width) * span;
    pick(points.reduce((best, p, i) => (Math.abs(p.price - price) < Math.abs(points[best]!.price - price) ? i : best), 0));
  };

  const step = (e: KeyboardEvent) => {
    const by = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1, Home: -points.length, End: points.length }[e.key];
    if (!by) return;
    e.preventDefault();
    pick(Math.min(points.length - 1, Math.max(0, at + by)));
  };

  return (
    <div className={s.plot} onPointerDown={pull} onPointerMove={pull} onKeyDown={step} role="slider" tabIndex={0} aria-label="Price at the end"
      aria-valuemin={first} aria-valuemax={first + span} aria-valuenow={now.price} aria-valuetext={`at ${now.priceText}, ${text}`}>
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
        <defs>
          <clipPath id={`${id}g`}><rect x="0" y="0" width="100" height={y(0)} /></clipPath>
          <clipPath id={`${id}l`}><rect x="0" y={y(0)} width="100" height={100 - y(0)} /></clipPath>
        </defs>
        <g className={s.grow}>
          <path d={area} className={s.gainArea} clipPath={`url(#${id}g)`} />
          <path d={area} className={s.lossArea} clipPath={`url(#${id}l)`} />
          {faint >= 0 && <path d={path(faint)} className={s.faint} />}
          <path d={path(way.series)} className={s.gainLine} clipPath={`url(#${id}g)`} />
          <path d={path(way.series)} className={s.lossLine} clipPath={`url(#${id}l)`} />
        </g>
        <line x1="0" x2="100" y1={y(0)} y2={y(0)} className={s.zero} />
        <line x1={x(now.price)} x2={x(now.price)} y1="0" y2="100" className={s.cursor} />
      </svg>
      {high > 0 && zero > 9 && <span className={s.side} style={{ top: `${zero}%` }}>gain</span>}
      {low < 0 && zero < 91 && <span className={s.side} data-loss style={{ top: `${zero}%` }}>loss</span>}
      {faint >= 0 && <span className={s.today} style={{ top: `${y(points[0]!.values[faint]!.value)}%` }}>if you closed it today, by a model</span>}
      <i className={s.knob} style={{ left: `${left}%`, top: `${top}%` }} />
      <p className={s.says} aria-live="polite" data-side={value < 0 ? "loss" : value > 0 ? "gain" : "even"} data-left={left > 60 || undefined} data-at={top < 22 ? "top" : top > 78 ? "foot" : undefined} style={{ left: `${left}%`, top: `${top}%` }}>
        <b>{text}</b>if it ends at {now.priceText}
      </p>
    </div>
  );
}
