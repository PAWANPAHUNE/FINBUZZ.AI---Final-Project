import { useEffect, useId, useRef, useState } from "react";
import type { Board } from "./board";
import { LEAST_CANDLE, makeBoard } from "./board";
import styles from "./charts.module.css";
import { colours, onLook, type Colours } from "./colours";
import { useGroup } from "./group";
import type { Read } from "./read";
import { Reading } from "./Reading";
import { periods } from "./scale";

/** About the width of the axis of values, before it is drawn. */
const AXIS = 72;

/** A chart over time: read it with the pointer or the arrow keys, cut it to a period, pull it. */
export default function TimeChart({ read, group, onRead, onFail }: { read: Read; group: string | undefined; onRead: (n: number | null) => void; onFail: () => void }) {
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  const board = useRef<Board | null>(null);
  const ink = useRef<Colours | null>(null);
  const shared = useGroup(group, id, read.x);
  const [seen, setSeen] = useState({ from: 0, to: read.x.length - 1 });
  const [narrow, setNarrow] = useState(false);
  const cuts = periods(read.clock);
  const last = read.x.length - 1;
  // The board lives longer than one drawing of this component: it always calls the newest of these.
  const says = useRef({ shared, onFail });
  useEffect(() => { says.current = { shared, onFail }; });
  const quiet = useRef(false);

  useEffect(() => {
    let made: Board;
    const paint = () => { ink.current = colours(); board.current?.repaint(); };
    ink.current = colours();
    try {
      made = makeBoard(box.current!, read, () => ink.current!, {
        onRead: (n) => says.current.shared.read(n),
        onLook: (now) => {
          setSeen((before) => (before.from === now.from && before.to === now.to ? before : now));
          setNarrow(made ? made.plotWidth() / (now.to - now.from + 1) < LEAST_CANDLE : false);
          if (!quiet.current) says.current.shared.look(now.from, now.to);
        },
      });
    } catch {
      says.current.onFail();
      return;
    }
    board.current = made;
    // The first look at candles is the longest period in which a day has room for its body.
    const wide = Math.min(made.plotWidth() || Infinity, box.current!.clientWidth - AXIS);
    const fits = read.candles && wide / read.x.length < LEAST_CANDLE ? [...cuts].reverse().find((c) => wide / (read.x.length - c.from) >= LEAST_CANDLE) : undefined;
    const held = says.current.shared.seen, from = says.current.shared.find(held?.from), to = says.current.shared.find(held?.to);
    if (held && from !== null && to !== null) made.look(from, to, false);
    else made.look(fits?.from ?? 0, last, false);
    const measure = requestAnimationFrame(() => says.current.shared.setWidth(Math.ceil(made.widthOfAxis())));
    const stop = onLook(paint);
    return () => { cancelAnimationFrame(measure); stop(); made.remove(); board.current = null; };
  }, [read]);

  useEffect(() => { board.current?.show(shared.at); onRead(shared.at); }, [shared.at, onRead]);
  useEffect(() => { if (group && shared.width) board.current?.setWidthOfAxis(shared.width); }, [group, shared.width]);
  // Another chart of the group was cut or pulled.
  useEffect(() => {
    if (!shared.seen || shared.seen.by === id) return;
    const from = shared.find(shared.seen.from), to = shared.find(shared.seen.to), now = board.current?.seen();
    if (from === null || to === null || !now || (now.from === from && now.to === to)) return;
    quiet.current = true;
    board.current!.look(from, to, false);
    const later = requestAnimationFrame(() => { quiet.current = false; });
    return () => { cancelAnimationFrame(later); quiet.current = false; };
  }, [shared.seen, id]);

  const go = (n: number | null) => {
    shared.read(n);
    if (n === null || (n >= seen.from && n <= seen.to)) return;
    // The line is always in sight: the chart follows it.
    const wide = seen.to - seen.from, from = Math.max(0, Math.min(last - wide, n - Math.round(wide / 2)));
    board.current?.look(from, from + wide, false);
  };
  const key = (pressed: string): boolean => {
    const by = { "+": 0.5, "=": 0.5, "-": 2, "_": 2 }[pressed];
    if (pressed === "0") { board.current?.look(0, last, true); return true; }
    if (!by) return false;
    const wide = Math.max(5, Math.min(last, (seen.to - seen.from) * by));
    const middle = shared.at ?? seen.to, part = (middle - seen.from) / Math.max(1, seen.to - seen.from);
    const from = Math.max(0, Math.min(last - wide, Math.round(middle - wide * part)));
    board.current?.look(from, Math.min(last, Math.round(from + wide)), true);
    return true;
  };
  return (
    <>
      {cuts.length > 0 && (
        <div className={`tabs ${styles.periods}`} role="group" aria-label="Period">
          {cuts.map((c) => (
            <button type="button" key={c.label} className={`tab ${styles.period}`} aria-pressed={last - seen.to <= 1 && Math.abs(seen.from - c.from) <= 1} onClick={() => board.current?.look(c.from, last, true)}>{c.label}</button>
          ))}
        </div>
      )}
      <Reading label={`${read.title}. Arrow keys read it one by one, plus and minus zoom.`} count={read.x.length} at={shared.at} say={read.say} onRead={go} onKey={key} fromEnd>
        <div ref={box} className={`${styles.canvas} ${read.candles ? styles.tall : ""}`} aria-hidden="true" />
      </Reading>
      {read.candles && narrow && <p className="small quiet">A day is too narrow for a candle here, so a line joins the closing prices. Choose a shorter period to see the candles.</p>}
    </>
  );
}
