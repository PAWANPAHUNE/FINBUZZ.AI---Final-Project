import { type CSSProperties } from "react";
import { money } from "../../lib/figures";
import s from "./face.module.css";

/** A place in the plot, in percent. */
export const at = (x: number, y: number) => ({ left: `${x}%`, top: `${y}%` }) as CSSProperties;

/** A hundred lights, as many lit as futures that make it. */
export function Lights({ lit }: { lit: number }) {
  return (
    <span className={s.lights} aria-hidden="true">
      {Array.from({ length: 100 }, (_, i) => <i key={i} data-lit={i < lit || undefined} style={{ "--at": i } as CSSProperties} />)}
    </span>
  );
}

/** The person's monthly amount, in one row: pull it, or take the sum that would be enough. What is
 *  chosen here is theirs; the figures wait for a new answer. */
export function Monthly({ value, sent, enough, waits, what = "", onChoose, onTake }: {
  value: number; sent: number; enough: { value: number; text: string } | null; waits: boolean;
  /** What the sum is enough for, when that is not plain: " for each goal". */
  what?: string;
  onChoose: (v: number) => void; onTake: (v: number) => void;
}) {
  const most = Math.ceil((Math.max(sent, enough?.value ?? 0) * 2) / 5000) * 5000 || 50000;
  return (
    <div className={s.monthly}>
      <label htmlFor="goals-monthly">You pay <output>{money(value)}</output></label>
      <span className={s.pull}>
        <input id="goals-monthly" type="range" min={0} max={most} step={500} value={value} aria-valuetext={`${money(value)} a month`}
          onChange={(e) => onChoose(Number(e.target.value))} />
        {enough && <i style={{ "--part": Math.min(1, enough.value / most) } as CSSProperties} aria-hidden="true" />}
      </span>
      {waits
        ? <p role="status">Working it out for {money(value)}</p>
        : enough && (Math.abs(enough.value - sent) < 1
          ? <p>This is enough{what}</p>
          : <button type="button" onClick={() => onTake(enough.value)}>{enough.text} {sent > enough.value ? "is" : "would be"} enough{what}</button>)}
    </div>
  );
}
