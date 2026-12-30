import { useState } from "react";
import type { Tested } from "./read";
import css from "./face.module.css";

const thin = (n: number) => Math.max(1, Math.floor(n / 600));

/** Two accounts over the years. Where yours fell below its old high, the ground opens. */
export function Canyon({ view, still }: { view: Tested; still: boolean }) {
  const [at, setAt] = useState<number | null>(null);
  const { days, fall } = view;
  const last = days.length - 1;
  const all = [view.opening?.at, ...days.flatMap((d) => [d.mine, d.index])].filter((v): v is number => v != null);
  const low = Math.min(...all);
  const high = Math.max(...all);
  const room = (high - low) * 0.08 || 1;
  const x = (i: number) => (last > 0 ? (i / last) * 1000 : 500);
  const y = (v: number) => ((high + room - v) / (high - low + room * 2)) * 1000;

  const path = (key: "mine" | "index", from = 0, to = last) => {
    let pen = "M";
    let out = "";
    for (let i = from; i <= to; i++) {
      const v = days[i]?.[key];
      if (v == null) { pen = "M"; continue; }
      if (pen === "L" && i % thin(days.length) && i !== to && i !== fall?.deep) continue;
      out += `${pen}${x(i).toFixed(1)} ${y(v).toFixed(1)} `;
      pen = "L";
    }
    return out;
  };
  const peak = fall ? days[fall.begin]?.mine : null;
  const gorge = fall && peak != null
    ? `${path("mine", fall.begin, fall.over)}L${x(fall.over)} ${y(peak)} L${x(fall.begin)} ${y(peak)} Z`
    : null;
  const held = at === null ? days[last] : days[at];

  return (
    <div className={css.chart} data-picture>
      <div className={`${css.plot} ${still ? "" : css.arrive}`}>
        <svg viewBox="0 0 1000 1000" preserveAspectRatio="none" aria-hidden="true">
          <defs>
            <linearGradient id="test-gorge" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0" style={{ stopColor: "var(--c-loss)", stopOpacity: 0.08 }} />
              <stop offset="1" style={{ stopColor: "var(--c-loss)", stopOpacity: 0.6 }} />
            </linearGradient>
          </defs>
          {gorge && <path d={gorge} fill="url(#test-gorge)" />}
          {gorge && <line x1={x(fall!.begin)} x2={x(fall!.over)} y1={y(peak!)} y2={y(peak!)} className={css.rim} />}
          {view.opening && <line x1="0" x2="1000" y1={y(view.opening.at)} y2={y(view.opening.at)} className={css.start} />}
          <path d={path("index")} className={css.index} />
          <path d={path("mine")} className={css.mine} />
          {at !== null && <line x1={x(at)} x2={x(at)} y1="0" y2="1000" className={css.cursor} />}
        </svg>
        {fall && days[fall.deep]?.mine != null && (
          <>
            <i className={css.deepest} style={{ left: `${x(fall.deep) / 10}%`, top: `${y(days[fall.deep]!.mine!) / 10}%` }} />
            <p className={css.worst} data-left={x(fall.deep) > 700 || undefined} style={{ left: `${x(fall.deep) / 10}%`, top: `${y(days[fall.deep]!.mine!) / 10}%` }}><b>{fall.depth}</b>worst fall</p>
          </>
        )}
        {held && (
          <dl className={css.read}>
            <div><dt>{held.day}</dt></div>
            <div data-mine><dt>Your rules</dt><dd>{held.mineShown}</dd></div>
            <div><dt>The index</dt><dd>{held.indexShown}</dd></div>
          </dl>
        )}
        <input
          type="range" min={0} max={last} value={at ?? last} onChange={(e) => setAt(Number(e.target.value))} onBlur={() => setAt(null)}
          aria-label="Read both accounts on a day"
          aria-valuetext={held ? `${held.day}: your rules ${held.mineShown}, the index ${held.indexShown}` : undefined}
        />
      </div>

      <div className={css.axis}><span>{view.from}</span><span>{view.to}{view.held && <i>. The days to {view.held.to} are kept unseen</i>}</span></div>
    </div>
  );
}
