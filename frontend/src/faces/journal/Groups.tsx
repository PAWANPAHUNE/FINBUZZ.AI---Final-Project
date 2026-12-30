import { useRef, type CSSProperties } from "react";
import { useSize } from "../../lib/useSize";
import { Under } from "../../metal/Under";
import { Top } from "../portfolio/Top";
import css from "./face.module.css";
import type { All as Every, Habits as Seen, Saw } from "./together";

const MOST = 14;
const tone = (way: number) => (way < 0 ? { tone: "loss" as const } : way > 0 ? { tone: "gain" as const } : {});

/** All finished trades on an abacus: a wire for each type, what was won pushed to the right, what was lost to the left. */
export function All({ view, still }: { view: Every; still: boolean }) {
  return (
    <section className={css.room} data-still={still || undefined} data-fits aria-label="All finished trades">
      <Top figure={view.figure} under="all of them together, after charges" verdict={view.verdict} {...tone(view.way)} />
      <div className={css.abacus} data-picture>
        <Under soft={1} />
        <ul>
          {view.wires.slice(0, 6).map((w) => (
            <li key={w.name}>
              <span className={css.type}>{w.name}</span>
              <span className={css.wire}>
                <span role="img" aria-label={`${w.lost} lost`}>{beads(w.lost).map((n) => <i key={n} data-lost />)}{w.lost > MOST && <em>{w.lost}</em>}</span>
                <span role="img" aria-label={`${w.won} won`}>{w.won > MOST && <em>{w.won}</em>}{beads(w.won).map((n) => <i key={n} data-metal />)}</span>
              </span>
              <b data-way={w.way}>{w.result}</b>
            </li>
          ))}
          {!view.wires.length && <li><span className={css.type}>no trade yet</span><span className={css.wire} /><b /></li>}
        </ul>
        <p aria-hidden="true"><span>lost</span><span>won</span></p>
      </div>
      {view.warning && <p className={css.warning}>{view.warning}</p>}
    </section>
  );
}
const beads = (n: number) => Array.from({ length: Math.min(n, MOST) }, (_, i) => i);

/** Each habit is a seesaw over the line of no gain: the trades with the habit on one end, the others
 *  on the other. The end that hangs under the line is where it cost money. */
export function Habits({ view, still }: { view: Seen; still: boolean }) {
  const field = useRef<HTMLDivElement>(null), size = useSize(field);
  // On a phone the seesaws stand one under the other, each 300 high, as in face.module.css.
  const height = size.width <= 640 ? 300 : size.height || 300;
  const all = [...view.saws.flatMap((s) => s.pans.map((p) => p.at)), 0], high = Math.max(...all), low = Math.min(...all), room = high - low || 1;
  const y = (v: number) => 58 + ((high - v) / room) * (height - 168);
  return (
    <section className={css.room} data-still={still || undefined} data-fits aria-label="Habits in your trades">
      <Top figure={view.figure} under={view.under} verdict={view.verdict} {...tone(view.figure.startsWith("\u2212") ? -1 : 0)}>{view.broken && <p className={css.broken}>{view.broken}</p>}</Top>
      <div className={css.saws} data-picture ref={field} style={{ "--zero": `${y(0)}px`, ...(size.height ? {} : { height }) } as CSSProperties}>
        <Under soft={1} />
        <p className={css.zero}><span>no gain, no loss</span></p>
        {view.saws.slice(0, 4).map((s) => <OneSaw key={s.habit} saw={s} y={y} height={height} />)}
        {!view.saws.length && <p className={css.none}>A habit shows when some of your trades have it and others do not.</p>}
      </div>
      {view.warning && <p className={css.warning}>{view.warning}</p>}
    </section>
  );
}

function OneSaw({ saw, y, height }: { saw: Saw; y: (v: number) => number; height: number }) {
  const [a, b] = saw.pans, from = y(a.at), to = y(b.at), foot = height - 34;
  const end = (p: typeof a, left: string, at: number) => (
    <>
      <i data-metal={p.at >= 0 ? "" : undefined} data-under={p.at < 0 || undefined} style={{ left, top: at }} />
      <p style={{ left, top: at }} data-low={p.at < 0 || undefined}><b>{p.average}</b><span>{p.name}</span></p>
    </>
  );
  return (
    <figure className={css.saw}>
      <svg viewBox={`0 0 100 ${height}`} preserveAspectRatio="none" aria-hidden="true">
        <line x1="22" x2="78" y1={from} y2={to} />
        <line x1="50" x2="50" y1={(from + to) / 2} y2={foot} data-post />
      </svg>
      {end(a, "22%", from)}{end(b, "78%", to)}
      <figcaption>{saw.habit}</figcaption>
    </figure>
  );
}
