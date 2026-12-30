import { useState } from "react";
import { rough } from "../../lib/figures";
import type { Dossier } from "./read";
import { endOf, scaleOf, sidesOf } from "./scale";
import css from "./face.module.css";

/** The price above, and under it the floor of what the business supports: one scale, from nothing upward. */
export function Chart({ view, still }: { view: Dossier; still: boolean }) {
  const [at, setAt] = useState<number | null>(null);
  const [grown, setGrown] = useState<number | null>(null);
  const value = grown === null ? view.value : view.growth[grown] ?? view.value;
  const part = scaleOf(view), up = (v: number) => `${part(v) * 100}%`;
  const last = view.days.length - 1;
  const x = (i: number) => (last > 0 ? (i / last) * 1000 : 1000);
  const line = view.days
    .map((d, i) => (d.close === null ? "" : `${i === 0 || view.days[i - 1]?.close === null ? "M" : "L"}${x(i)} ${1000 - part(d.close) * 1000}`))
    .join(" ");
  const whole = (v: number) => rough(v, view.unit).replace(/\.00$/, "");
  const sides = value && sidesOf(view.days, value, part);
  const held = at === null ? undefined : view.days[at];
  const dot = held ?? view.days[last];
  const price = held?.close ?? view.price.at;

  return (
    <figure className={`${css.chart} ${still ? "" : css.arrive}`}>
      <div className={css.plot} onPointerLeave={() => setAt(null)}>
        {value && price !== null && price > value.high.at && <div className={css.gap} style={{ bottom: up(value.high.at), height: up(price - value.high.at) }} />}
        {value && (
          <>
            {/* Under the lowest case the ground is solid. Up to the highest it is only mist: some cases carry it. */}
            <div className={css.ground} style={{ height: up(value.low.at) }} />
            <div className={css.mist} style={{ bottom: up(value.low.at), height: up(value.high.at - value.low.at) }}>
              <p data-line="high" data-side={sides!.high}>Its {view.way} supports at most <b>{whole(value.high.at)}</b></p>
              <p data-line="low" data-side={sides!.low}>and at least <b>{whole(value.low.at)}</b></p>
            </div>
          </>
        )}
        {view.days.length > 0 ? (
          <>
            <svg viewBox="0 0 1000 1000" preserveAspectRatio="none" aria-hidden="true">
              <path d={line} className={css.price} />
            </svg>
            {held?.close != null && (
              <p className={css.held} data-side={at! < last * 0.1 ? "start" : at! > last * 0.9 ? "end" : undefined} style={{ left: `${x(at!) / 10}%`, bottom: up(held.close) }}><b>{held.shown}</b> on {held.day}</p>
            )}
            {held === undefined && dot?.close != null && <p className={css.now} data-side={endOf(view.days, part)} style={{ bottom: up(dot.close) }}><span>Price </span><b>{dot.shown}</b></p>}
            {dot?.close != null && <i className={css.bead} style={{ left: `${x(at ?? last) / 10}%`, bottom: up(dot.close) }} />}
            <input
              type="range" min={0} max={last} value={at ?? last} onChange={(e) => setAt(Number(e.target.value))} onBlur={() => setAt(null)}
              onPointerMove={(e) => { const b = e.currentTarget.getBoundingClientRect(); setAt(Math.max(0, Math.min(last, Math.round(((e.clientX - b.left) / b.width) * last)))); }}
              aria-label="Read the price on a day" aria-valuetext={dot ? `${dot.shown} on ${dot.day}` : undefined}
            />
          </>
        ) : view.price.at !== null && <div className={css.only} style={{ bottom: up(view.price.at) }} />}
      </div>
      {view.growth.length > 1 && (
        <figcaption className={css.pull}>
          <span id="share-growth">If its {view.way} grows each year by</span>
          <span className="either" role="group" aria-labelledby="share-growth">
            {view.growth.map((g, i) => <button key={g.growth} type="button" aria-pressed={grown === i} onClick={() => setGrown(i)}>{g.growth}</button>)}
            <button type="button" aria-pressed={grown === null} onClick={() => setGrown(null)}>any of these</button>
          </span>
        </figcaption>
      )}
    </figure>
  );
}
