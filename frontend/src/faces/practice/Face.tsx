import { useEffect, useState } from "react";
import { rough } from "../../lib/figures";
import { Top } from "../portfolio/Top";
import type { FaceProps } from "../types";
import css from "./face.module.css";
import { readPractice, verdict } from "./read";
import { Stage } from "./Stage";
import { Strip } from "./Strip";

const FRAME_MS = 650, HELD = 3, WAITS = 2;

/** `busy`: a day goes by now. A second press does nothing then, and the button keeps the focus. */
export function Face({ answer, more, still = false, busy = false, onTry, onOpen }: FaceProps & { busy?: boolean }) {
  const view = readPractice(answer, more);
  const last = view.frames.length - 1;
  const [chosen, setChosen] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const at = chosen === null ? last : Math.min(chosen, last);
  const frame = view.frames[at];

  useEffect(() => {
    if (!playing) return;
    if (at >= last) { setPlaying(false); setChosen(null); return; }
    const timer = setTimeout(() => setChosen(at + 1), FRAME_MS);
    return () => clearTimeout(timer);
  }, [playing, at, last]);

  if (view.alone && view.market) return (
    <section className={css.room} data-fits aria-label="Practice market">
      <Top figure={view.market.index} under={`the index, ${view.market.day}`} verdict={verdict(view, at)} />
      <div data-picture><Stage view={view} at={at} onShare={() => undefined} /></div>
    </section>
  );
  const go = (put: Record<string, unknown>) => { setPlaying(false); setChosen(null); if (!busy) onTry?.(put); };
  const held = view.held(at);
  const next = (
    <>
      <p>{view.waits.length ? "Waits for this day" : "The next day"}</p>
      {view.waits.length > 0 && (
        <ul>
          {view.waits.slice(0, WAITS).map((w) => <li key={w}>{w}</li>)}
          {view.waits.length > WAITS && <li>and {view.waits.length - WAITS} more</li>}
        </ul>
      )}
      {onTry && (view.next || view.own) && (
        <button type="button" className={css.play} aria-disabled={busy} onClick={() => go(view.next ?? {})}>
          {view.next && <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 2v12l11-6z" /></svg>}{view.next ? "Next day" : "Bring it up to date"}
        </button>
      )}
      {view.replay && !view.next && <p>This replay is over</p>}
    </>
  );
  return (
    <section className={css.room} data-still={still || undefined} data-fits aria-label="Practice market">
      <Top tone="yours" verdict={verdict(view, at)} figure={frame?.mine != null ? rough(frame.mine, "INR") : view.money}
        under={frame ? <>practice money, evening of {frame.day}{view.hidden && " (a made-up date)"}</> : "practice money"}>
        {frame?.index != null && <p className={css.beside}><span>The same money in the index</span>{rough(frame.index, "INR")}</p>}
      </Top>
      <Strip view={view} at={at} onAt={(i) => { setPlaying(false); setChosen(i); }} next={next} />
      <div className={css.under}>
        {held.slice(0, HELD).map((h) => (
          <button key={`${h.symbol}${h.bought}`} type="button" onClick={() => onOpen?.({ kind: "share", id: h.symbol })}>
            <b>{h.shares} {h.symbol}</b>{h.gain && <span data-up={h.up}>{h.gain}</span>}
          </button>
        ))}
        {held.length > HELD && <button type="button" onClick={() => onOpen?.({ kind: "page", id: "held" })}>and {held.length - HELD} more</button>}
        {!held.length && <p>It holds no shares{at < last ? " on this evening" : ""}.</p>}
        <div>
          {onTry && view.next && <button type="button" data-bare aria-disabled={busy} onClick={() => go({ ...view.next, days: 5 })}>Five days</button>}
          {onTry && view.next && <button type="button" data-bare aria-disabled={busy} onClick={() => go({ ...view.next, days: undefined, until_something: true })}>Until something happens</button>}
        {last > 1 && !still && <button type="button" data-bare onClick={() => { if (!playing) setChosen(0); setPlaying(!playing); }}>{playing ? "Stop" : "Watch it again"}</button>}
        </div>
      </div>
    </section>
  );
}
