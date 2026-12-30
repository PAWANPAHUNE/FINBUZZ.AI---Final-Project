import type { MarketView } from "./read";
import css from "./face.module.css";

/** The year behind: pull along it, and the lamps show that day. */
export function History({ series, at, onAt }: { series: MarketView["series"]; at: number; onAt: (i: number) => void }) {
  const last = series.length - 1, x = (i: number) => (last ? (i / last) * 1000 : 500);
  // A day without a figure breaks the line.
  const line = series.map((p, i) => (p.at === null ? "" : `${i === 0 || series[i - 1]?.at === null ? "M" : "L"}${x(i)} ${100 - p.at}`)).join(" ");
  const whole = series.every((p) => p.at !== null), held = series[at];
  return (
    <div>
      <div className={css.track}>
        <svg viewBox="0 0 1000 100" preserveAspectRatio="none" aria-hidden="true">
          {whole && <path d={`${line} L1000 100 L0 100 Z`} className={css.area} />}
          <path d={line} className={css.line} />
        </svg>
        {held?.at != null && <i className={css.bead} style={{ left: `${x(at) / 10}%`, top: `${100 - held.at}%` }} />}
        <input
          type="range" min={0} max={last} value={at} onChange={(e) => onAt(Number(e.target.value))}
          aria-label="Choose a day of the year behind" aria-valuetext={held ? `${held.day}, ${held.shown}` : undefined}
        />
      </div>
      <div className={css.ends}>
        <span>{series[0]?.day}</span>
        <span>{at === last ? "Pull the drop through the year" : ""}</span>
        {at === last ? <span>{series[last]?.day}</span> : <button type="button" onClick={() => onAt(last)}>Back to {series[last]?.day}</button>}
      </div>
    </div>
  );
}
