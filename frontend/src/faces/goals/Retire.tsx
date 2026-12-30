import { useState } from "react";
import s from "./face.module.css";
import { at } from "./parts";
import type { View, Year } from "./read";

type Retire = Extract<View, { kind: "retire" }>;

/** The spread of the money at every age, as the answer has it. */
export function RetireCone({ view }: { view: Retire }) {
  const { points } = view;
  const [picked, setPicked] = useState<number | null>(null);
  const top = Math.max(...points.map((p) => p.high)) * 1.06;
  const peak = points.reduce((best, p, i) => (p.mid > points[best]!.mid ? i : best), 0);
  const index = Math.min(picked ?? peak, points.length - 1);
  const now = points[index]!;
  const x = (i: number) => (i / (points.length - 1)) * 100;
  const y = (sum: number) => 100 - (sum / top) * 100;
  const line = (key: keyof Pick<Year, "low" | "mid" | "high">) => points.map((p, i) => `${x(i)},${y(p[key])}`).join(" L ");
  const under = points.map((p, i) => `${x(i)},${y(p.low)}`).reverse().join(" L ");
  const first = points[0]!, last = points.at(-1)!;
  const point = (clientX: number, box: DOMRect) =>
    setPicked(Math.round(Math.min(1, Math.max(0, (clientX - box.left) / box.width)) * (points.length - 1)));

  return (
    <>
      <div className={s.plot} data-read role="slider" tabIndex={0} aria-label="Read the cone at an age" aria-valuemin={first.age} aria-valuemax={last.age} aria-valuenow={now.age}
        aria-valuetext={`age ${now.age}, middle ${now.midText}`} onKeyDown={(e) => { const by = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[e.key]; if (by) { e.preventDefault(); setPicked(Math.min(points.length - 1, Math.max(0, index + by))); } }}
        onPointerMove={(e) => point(e.clientX, e.currentTarget.getBoundingClientRect())}
        onPointerDown={(e) => point(e.clientX, e.currentTarget.getBoundingClientRect())}>
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          <defs>
            <linearGradient id="retire-band" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0" className={s.beamTo} /><stop offset="1" className={s.beamFrom} />
            </linearGradient>
          </defs>
          <g className={s.grow}>
            <path d={`M ${line("high")} L ${under} Z`} fill="url(#retire-band)" />
            <path d={`M ${line("high")}`} className={s.edge} />
            <path d={`M ${line("mid")}`} className={s.middle} />
            <path d={`M ${line("low")}`} className={s.lowEdge} />
          </g>
          <line x1="99.8" x2="99.8" y1="0" y2="100" className={s.goalLine} />
          <line x1={x(index)} x2={x(index)} y1="0" y2="100" className={s.cursor} />
        </svg>
        <dl className={s.reading} aria-live="polite">
          <div><dt>At age</dt><dd>{now.age}</dd></div>
          <div><dt>Best tenth</dt><dd>{now.highText}</dd></div>
          <div><dt>Middle</dt><dd>{now.midText}</dd></div>
          <div data-low><dt>Worst tenth</dt><dd>{now.lowText}</dd></div>
        </dl>
        {([["high", now.high], ["mid", now.mid], ["low", now.low]] as const).map(([k, v]) => <i key={k} className={s.dot} data-k={k} style={at(x(index), y(v))} />)}
      </div>
      <div className={s.axis}><span style={{ left: 0 }}>age {first.age}</span><span style={{ left: "100%" }} data-last>age {last.age}, in today's money</span></div>
    </>
  );
}
