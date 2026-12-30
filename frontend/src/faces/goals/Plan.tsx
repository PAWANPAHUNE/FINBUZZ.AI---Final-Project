import s from "./face.module.css";
import { at } from "./parts";
import type { View } from "./read";

type Plan = Extract<View, { kind: "plan" }>;

/** The first goal's futures as a cone. Only its end is worked out, so nothing is read in between. */
export function PlanCone({ view }: { view: Plan }) {
  const { ends, goals } = view;
  const [first, ...others] = goals;
  if (!ends || !first) return <p className={s.sub}>This answer has no spread of futures, so no cone is drawn.</p>;
  const top = Math.max(ends.high, ...goals.map((g) => g.cost)) * 1.12;
  const last = Math.max(...goals.map((g) => g.years), 1);
  const x = (years: number) => (years / last) * 100;
  const y = (sum: number) => 100 - (sum / top) * 100;
  const end = x(first.years);
  // Three words of one line stand above each other, also where the futures end close together.
  const apart = 13, mid = Math.min(Math.max(y(ends.mid), apart), 100 - 2 * apart);
  const places = { high: Math.min(y(ends.high), mid - apart), mid, low: Math.max(y(ends.low), mid + apart) };
  const cone = (to: number) => `M 0,100 C ${end * 0.45},97 ${end * 0.75},${to + (100 - to) * 0.22} ${end},${to}`;
  const back = `L ${end},${y(ends.low)} C ${end * 0.75},${y(ends.low) + (100 - y(ends.low)) * 0.22} ${end * 0.45},97 0,100 Z`;

  return (
    <>
      <div className={s.plot} role="img" data-far={end > 80 || undefined}
        aria-label={`In ${first.years} years, one in ten futures ends below ${ends.lowText}, half below ${ends.midText}, one in ten above ${ends.highText}. ${first.name} costs ${first.costText} then.`}>
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          <defs>
            <linearGradient id="goal-beam" x1="0" x2="1" y1="0" y2="0">
              <stop offset="0" className={s.beamFrom} /><stop offset="1" className={s.beamTo} />
            </linearGradient>
          </defs>
          <g className={s.grow}>
            <path d={`${cone(y(ends.high))} ${back}`} fill="url(#goal-beam)" />
            <path d={cone(y(ends.mid))} className={s.middle} />
            <line x1={end} x2={end} y1={y(ends.high)} y2={y(ends.low)} className={s.endBar} />
            {ends.low < first.cost && <line x1={end} x2={end} y1={y(Math.min(first.cost, ends.high))} y2={y(ends.low)} className={s.endShort} />}
          </g>
          <line x1="0" x2={end} y1={y(first.cost)} y2={y(first.cost)} className={s.goalLine} />
          {others.map((g) => <line key={g.name} x1={x(g.years)} x2={x(g.years)} y1={y(g.cost)} y2="100" className={s.drop} />)}
        </svg>

        <p className={s.goalName} style={at(0, y(first.cost))}><b>{first.name}</b>{first.costText}{first.reached && <span>{first.reachedText}</span>}</p>
        <p className={s.end} style={at(end, places.high)}><span>best tenth</span>{ends.highText}</p>
        <p className={s.end} data-mid style={at(end, places.mid)}><span>middle</span>{ends.midText}</p>
        <p className={s.end} data-short={ends.low < first.cost || undefined} style={at(end, places.low)}><span>worst tenth</span>{ends.lowText}</p>
        {others.map((g) => (
          <div key={g.name}>
            <i className={s.flag} style={at(x(g.years), y(g.cost))} />
            <p className={s.farGoal} style={at(x(g.years), y(g.cost))}><b>{g.name}</b>{g.costText}{g.reached && <span>{g.reachedText}</span>}</p>
          </div>
        ))}
      </div>
      <div className={s.axis} data-far={end > 80 || undefined}>
        <span style={{ left: 0 }}>today</span>
        {goals.map((g) => <span key={g.name} style={{ left: `${x(g.years)}%` }} data-last={g.years === last || undefined}>{g.years} years</span>)}
      </div>
    </>
  );
}
