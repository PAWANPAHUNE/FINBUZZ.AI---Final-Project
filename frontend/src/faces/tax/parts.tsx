import type { CSSProperties } from "react";
import { Under } from "../../metal/Under";
import s from "./face.module.css";
import type { Lot, Step, View, Way } from "./read";

const vars = (v: Record<string, string | number>) => v as CSSProperties;
const YEAR = 365.25 * 24 * 3600 * 1000;

/** The bill as steps: each begins where the one before it ended. */
export function Waterfall({ steps, total }: { steps: Step[]; total: { label: string; text: string } | null }) {
  const ends = steps.flatMap((x) => [x.from, x.to]);
  const low = Math.min(0, ...ends), range = Math.max(...ends, low + 1) - low;
  const x = (v: number) => ((v - low) / range) * 100;
  return (
    <div className={s.water} data-picture>
    <Under />
    <ol className={s.bill}>
      {steps.map((step, i) => (
        <li key={step.label} style={vars({ "--at": i })}>
          <span className={s.what}>{step.label}</span>
          <span className={s.run}>
            <i data-tone={step.tone} data-none={step.from === step.to || undefined} data-metal={step.from !== step.to && (step.tone === "gain" || step.tone === "left") ? "" : undefined} data-corner="16"
              style={{ left: `${x(Math.min(step.from, step.to))}%`, width: `${(Math.abs(step.to - step.from) / range) * 100}%` }} />
          </span>
          <span className={s.sum}>{step.text}</span>
        </li>
      ))}
      {total && <li className={s.total}><span className={s.what}>{total.label}</span><span /><span className={s.sum}>{total.text}</span></li>}
    </ol>
    </div>
  );
}

export function FreeMeter({ free }: { free: NonNullable<Extract<View, { kind: "bill" }>["free"]> }) {
  return (
    <div className={s.meter}>
      <p>Free each year: <b>{free.usedText}</b> used of {free.mostText}</p>
      <span><i style={{ width: `${Math.min(100, free.part * 100)}%` }} /></span>
    </div>
  );
}

/** Each sold lot from the day it was bought to the day it was sold, with the mark after which it is long held. */
export function Lots({ lots, months }: { lots: Lot[]; months: number | null }) {
  const time = (d: string) => Date.parse(d);
  const marks = lots.map((l) => (months === null ? time(l.from) : time(l.from) + (months / 12) * YEAR));
  const start = Math.min(...lots.map((l) => time(l.from)));
  const span = Math.max(...lots.map((l) => time(l.to)), ...marks) - start || 1;
  const x = (t: number) => ((t - start) / span) * 100;
  return (
    <ol className={s.lots}>
      {lots.map((lot, i) => (
        <li key={`${lot.symbol}-${i}`} style={vars({ "--at": i })}>
          <p><b>{lot.symbol}</b> {lot.fromText} to {lot.toText}<em data-long={lot.long || undefined}>{lot.long ? "held long" : "held short"}: {lot.rateText}</em></p>
          <span className={s.life}>
            <i className={s.held} style={{ left: `${x(time(lot.from))}%`, width: `${x(time(lot.to)) - x(time(lot.from))}%` }} />
            {lot.long && months !== null && <i className={s.after} style={{ left: `${x(marks[i]!)}%`, width: `${x(time(lot.to)) - x(marks[i]!)}%` }} />}
            {months !== null && <i className={s.mark} style={{ left: `${x(marks[i]!)}%` }} />}
          </span>
        </li>
      ))}
    </ol>
  );
}

/** A sale not made yet: the day it was bought, and the day from which it costs less. */
export function Wait({ view }: { view: Extract<View, { kind: "sale" }> }) {
  if (!view.later) return null;
  return (
    <div className={s.wait}>
      <p>Bought<b>{view.boughtText}</b></p>
      <span aria-hidden="true" />
      <p className={s.from}>Less tax from<b>{view.later.fromText}</b><em>{view.later.lessText} less</em></p>
    </div>
  );
}

/** Each way as a column: the whole is the return, the gold is what stays, the top is what tax takes. */
export function Ways({ ways }: { ways: Way[] }) {
  const most = Math.max(...ways.map((w) => w.before), 1);
  return (
    <div className={s.towers} data-picture>
    <Under />
    <ul className={s.ways}>
      {ways.map((w, i) => (
        <li key={w.name} data-best={w.best || undefined} style={vars({ "--at": i })}>
          <span className={s.tower}>
            <i className={w.after === null ? s.unsure : s.tax} style={w.after === null ? { height: `${(w.before / most) * 100}%` } : { bottom: `${(w.after / most) * 100}%`, height: `${(Math.max(0, w.before - w.after) / most) * 100}%` }} />
            {w.after !== null && <i className={s.kept} data-metal data-corner="20" data-lift={w.best ? 0.4 : 0} style={{ height: `${(w.after / most) * 100}%` }} />}
          </span>
          <b>{w.name}</b>
          <span className={s.after_}>{w.afterText}{w.after !== null && <small> a year</small>}</span>
          <span className={s.before}>before tax {w.beforeText}</span>
        </li>
      ))}
    </ul>
    </div>
  );
}
