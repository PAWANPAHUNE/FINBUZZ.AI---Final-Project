import { Under } from "../../metal/Under";
import s from "./face.module.css";
import type { View } from "./read";

type Of<K extends View["kind"]> = Extract<View, { kind: K }>;

/** One assumed return: one tall column of what was put in (yours) and what grew. */
export function Sum({ view }: { view: Of<"sum"> }) {
  const whole = view.putIn + Math.max(0, view.growth);
  return (
    <>
      <div className={s.sum}>
        <Under />
        <div className={s.putIn} data-metal data-corner="26" data-lift="0.85" style={{ flexGrow: view.putIn / whole }}><span>You put in</span><b>{view.inText}</b></div>
        {view.growth > 0 && <div className={s.growth} style={{ flexGrow: view.growth / whole }}><span>Growth</span><b>{view.growthText}</b></div>}
      </div>
      <p className={s.quiet}>One assumed return, not a forecast.</p>
    </>
  );
}

/** The longer a fund was held, the narrower what people got: a cone that closes. */
export function Record({ view }: { view: Of<"record"> }) {
  const high = Math.max(...view.periods.map((p) => p.best), 0), low = Math.min(...view.periods.map((p) => p.worst), 0);
  const y = (v: number) => ((high - v) / (high - low || 1)) * 100;
  const n = view.periods.length;
  const x = (i: number) => ((i + 0.5) / n) * 100;
  const shape = view.periods.map((p, i) => `${x(i)},${y(p.best)}`).join(" L ")
    + " L " + view.periods.map((p, i) => `${x(i)},${y(p.worst)}`).reverse().join(" L ");
  return (
    <>
      <p className={s.quiet}>Best and worst a year, by time held</p>
      <div className={s.plot} data-record>
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          <g className={s.grow}>
            <path d={`M ${shape} Z`} className={s.band} />
            <path d={`M ${view.periods.map((p, i) => `${x(i)},${y(p.middle)}`).join(" L ")}`} className={s.middle} />
          </g>
          <line x1="0" x2="100" y1={y(0)} y2={y(0)} className={s.zero} />
        </svg>
      </div>
      <dl className={s.columns} style={{ gridTemplateColumns: `repeat(${n}, minmax(0, 1fr))` }}>
        {view.periods.map((p) => (
          <div key={p.held}>
            <dt>{p.held}</dt>
            <dd>{p.bestText}</dd>
            <dd data-loss={p.worst < 0 || undefined}>{p.worstText}</dd>
          </div>
        ))}
      </dl>
      <details className={s.more}>
        <summary>The middle results</summary>
        <div>{view.periods.map((p) => <p key={p.held} className={s.sub}>{p.held}: {p.middleText}</p>)}</div>
      </details>
      <p className={s.quiet}>The past. No promise.</p>
    </>
  );
}

/** Two funds as two rounds of light; where they cross is what both hold. */
export function Overlap({ view }: { view: Of<"overlap"> }) {
  // The rounds move together as the shared part grows. A place on screen, not a figure.
  const apart = 190 - Math.min(100, view.overlap) * 1.5;
  return (
    <>
      <svg className={s.rounds} viewBox="0 0 400 230" role="img" aria-label={`${view.first} and ${view.second} have ${view.overlapText} of their money in the same shares`}>
        <circle cx={200 - apart / 2} cy="115" r="100" className={s.round} />
        <circle cx={200 + apart / 2} cy="115" r="100" className={s.round} />
      </svg>
      <div className={s.pair}><span>{view.first}</span><span>{view.second}</span></div>
      <ul className={s.shared}>
        {view.shares.map((h) => <li key={h.name}>{h.name}<span>{h.countsText}</span></li>)}
      </ul>
    </>
  );
}
