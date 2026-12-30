import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { wantsStill } from "../land/view";
import { Icon } from "../lib/Icon";
import { forge, type Piece } from "../metal/smith";
import type { AnswerRef, Story } from "./harness";
import { layOut, LOW, ringOf, tallOf, wordsOf, type LayOut, type Spot } from "./layout";
import { Mark } from "./Mark";
import { Pourer } from "./pourer";
import { agentOf, gaveOf, isBehind, many, nameOf, traceOf, tripsOf, type Place, type Scene } from "./scene";
import { seated, type May } from "./seats";
import styles from "./pour.module.css";

const MOST_FIGURES = 20, MOST_NARROW = 14;

/** The picture of a run at one moment: the Core, the tools it reached, the sources behind them, and
 *  at the end the figures of the answer around it. Everything in it is a saved step. */
export function Pour({ story, may, at, jumps, quick, picked, onPick, onPlace, plate, words, children }: {
  story: Story; may?: readonly May[] | undefined; at: Scene; jumps: number; quick: number;
  picked: AnswerRef | null; onPick: (figure: AnswerRef | null) => void; /** `isUsed`: something was done there already. */
  onPlace: (place: Place, isUsed: boolean) => void;
  /** What stands on the drop at the end. */
  plate: ReactNode; words: ReactNode; children?: ReactNode;
}) {
  const box = useRef<HTMLDivElement>(null), canvas = useRef<HTMLCanvasElement>(null), piece = useRef<Piece | null>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [lit, setLit] = useState<ReadonlySet<string>>(new Set());
  const pourer = useMemo(() => new Pourer(), []);
  const seats = useRef<Place[]>([]), all = useMemo(() => (seats.current = seated(seats.current, story, may)), [story, may]), trips = useMemo(() => tripsOf(story), [story]);
  const layout = useMemo(() => layOut(all, size.w, size.h, widthOf), [all, size]);

  useLayoutEffect(() => {
    const el = box.current!, measure = () => setSize((was) => (was.w === el.clientWidth && was.h === el.clientHeight ? was : { w: el.clientWidth, h: el.clientHeight }));
    measure();
    const seen = new ResizeObserver(measure);
    seen.observe(el);
    return () => seen.disconnect();
  }, []);
  useEffect(() => {
    const plain = canvas.current!;
    piece.current = forge(plain, (metal, t, dt) => pourer.draw(metal, t, dt));
    if (!piece.current) plain.dataset.plain = "";
    pourer.onLit = (place, on) => setLit((was) => { const next = new Set(was); if (on) next.add(place); else next.delete(place); return next; });
    return () => { piece.current?.stop(); pourer.onLit = () => {}; };
  }, [pourer]);

  const thinking = useMemo(() => {
    const known = new Map(story.work.map((t) => [t.id, t])), found = new Set<string>();
    for (const id of at.going) if (known.get(id)?.kind === "model") for (let up = known.get(known.get(id)!.parent ?? ""); up; up = known.get(up.parent ?? "")) if (up.kind === "helper") { found.add(agentOf(story, up).id); break; }
    return found;
  }, [story, at.going]);
  const isCode = story.made_by?.by === "code", before = useRef<{ jumps: number; layout: LayOut | null }>({ jumps: -1, layout: null });
  useEffect(() => {
    if (!size.w) return;
    const jump = before.current.jumps !== jumps || before.current.layout?.core.x !== layout.core.x || before.current.layout.core.y !== layout.core.y;
    before.current = { jumps, layout };
    pourer.show({
      layout, trips, done: at.done, going: at.going, core: at.core, thinking, plate: at.core === "done" && plate ? 1 : 0,
      goldWent: isCode || story.context.holdings?.model_saw === "figures", still: wantsStill(), quick,
    }, jump);
    piece.current?.wake(1400);
  }, [pourer, layout, size.w, trips, at, jumps, quick, thinking, plate, isCode, story]);

  const trace = useMemo(() => (picked ? traceOf(story, picked) : null), [story, picked]);
  useEffect(() => {
    if (!trace) return;
    pourer.trace(trace.turns);
    piece.current?.wake(1600);
  }, [pourer, trace]);

  const reached = useMemo(() => {
    const found = new Set<string>();
    for (const t of trips) if (at.done.has(t.turn) || at.going.has(t.turn) || at.next.has(t.turn)) for (const p of [t.to, ...t.behind]) found.add(p);
    return found;
  }, [trips, at]);
  const ended = (id: string) => trips.findLast((t) => (t.to === id || t.behind.includes(id)) && at.done.has(t.turn));
  const cameOf = (id: string) => { const last = ended(id); return last ? story.work.find((t) => t.id === last.turn)?.came ?? "" : ""; };
  const figures = useFigures(story, layout.narrow ? MOST_NARROW : MOST_FIGURES);
  // Whoever slept through the whole run has no part in the picture of it.
  const isIn = (p: Place) => layout.at.has(p.id) && (reached.has(p.id) || !at.over);
  const lookOf = (p: Place) => {
    const last = ended(p.id);
    return {
      "data-kind": p.kind, "data-asleep": !reached.has(p.id) || undefined, "data-full": (!!last && last.brings !== "nothing" && p.kind !== "source") || undefined,
      "data-lit": lit.has(p.id) || trace?.places.includes(p.id) || undefined, "data-empty": (last?.brings === "nothing" && last.to === p.id) || undefined,
    };
  };
  const under = wordsOf(layout.core, size.h), next = Math.min(...all.filter((p) => isBehind(p) && layout.at.has(p.id)).map((p) => layout.at.get(p.id)!.x));
  // What a tool says ends before the sources behind it begin.
  const roomOf = (p: Place, { x, r }: Spot) => (!layout.narrow && !isBehind(p) && next < Infinity ? next - x - 24 : size.w - x + r);
  const hidden = all.filter((p) => !layout.at.has(p.id) && (reached.has(p.id) || !at.over) && layout.seat(p.id));

  return (
    <div className={styles.pour} ref={box} data-narrow={layout.narrow || undefined} data-low={size.h < 400 || undefined} data-asks={children ? "" : undefined} style={layout.narrow ? { minHeight: tallOf(all, story.run.over ? 2 : 4) } : undefined} data-traced={trace && trace.places.length > 0 ? "" : undefined}>
      {size.w > 0 && (
        <svg className={styles.streams} aria-hidden="true">
          <Streams layout={layout} trips={trips} at={at} lit={lit} traced={trace?.places} />
          {/* The moulds lie under the metal that is poured into them. */}
          {all.filter(isIn).map((p) => { const { x, y, r } = layout.at.get(p.id)!; return <circle key={p.id} cx={x} cy={y} r={r - 1} {...lookOf(p)} />; })}
        </svg>
      )}
      <canvas ref={canvas} className={styles.metal} aria-hidden="true" />
      {all.filter(isIn).map((p) => {
        const spot = layout.at.get(p.id)!, last = ended(p.id);
        return (
          <button key={p.id} type="button" className={styles.place} {...lookOf(p)} style={{ left: spot.x, top: spot.y, "--r": `${spot.r}px`, "--room": `${roomOf(p, spot)}px`, "--name": `${layout.name}px` }} onClick={() => onPlace(p, reached.has(p.id))}>
            <span className={styles.well}><Mark of={p} /></span>
            <span className={styles.name}>
              <b>{p.name}{!reached.has(p.id) && <span className="sr">, not used yet</span>}</b>
              {gaveOf(story, p, at.done) && <em>{gaveOf(story, p, at.done)}</em>}
              {p.kind !== "source" && cameOf(p.id) && <small data-long={(cameOf(p.id).length > 27 && trips.some((t) => t.to === p.id && t.behind.length > 0)) || undefined}>{last?.brings === "closed" && <Icon name="kept" />}<span>{cameOf(p.id).replace("kept on this Mac", "kept here")}</span></small>}
            </span>
          </button>
        );
      })}
      {hidden.length > 0 && <Rest n={hidden.length} isAsleep={!hidden.some((p) => reached.has(p.id))} spot={layout.at.get("more")!} onOpen={() => { const used = hidden.find((p) => reached.has(p.id)); onPlace(used ?? hidden[0]!, !!used); }} />}
      <div className={styles.words} style={layout.narrow ? { width: "100%" } : { left: 36, width: layout.core.x * 2 - 72, top: under.top, "--lines": under.lines, ...(size.h < LOW && { "--say": "1.0625rem" }) }}>{words}</div>
      {at.over && plate && <div className={styles.plate} style={{ left: layout.core.x, top: layout.core.y, width: layout.core.r * 2.4, "--plate": `${Math.min(34, layout.core.r * 0.46)}px`, "--wide": `${layout.core.r * 2.1}px` }}>{plate}</div>}
      {(at.over || at.stage === "checks") && !at.check?.found.length && figures.length > 0 && <Ring figures={figures} core={layout.core} picked={picked} onPick={onPick} />}
      {children && <div className={styles.over}>{children}</div>}
    </div>
  );
}

/** A piece of a date is no figure: "04", "2024". */
const DAY = /^(?:0\d|(?:19|20)\d\d),?$/;

/** Each figure of the answer once, with its name when it is known in any place. */
export const useFigures = (story: Story, most = MOST_FIGURES): AnswerRef[] => useMemo(() => figuresOf(story, most), [story, most]);
export function figuresOf(story: Story, most = MOST_FIGURES): AnswerRef[] {
  const seen = new Set<string>(), named = new Map(story.answer_refs.filter((r) => r.label && r.text && r.turns[0]).map((r) => [`${r.text} ${r.turns[0]}`, r]));
  return story.answer_refs.filter((r) => !DAY.test(r.text ?? "")).map((r) => (r.label ? r : named.get(`${r.text} ${r.turns[0]}`) ?? r)).filter((r) => { const key = `${r.text ?? `${r.where}${r.start}`} ${r.label ?? ""} ${r.turns[0] ?? ""}`; return seen.has(key) ? false : seen.add(key); }).slice(0, most);
}

const Rest = ({ n, isAsleep, spot, onOpen }: { n: number; isAsleep: boolean; spot: { x: number; y: number; r: number }; onOpen: () => void }) => (
  <button type="button" className={styles.place} data-asleep={isAsleep || undefined} style={{ left: spot.x, top: spot.y, "--r": `${spot.r}px` }} onClick={onOpen}>
    <span className={styles.well}><Icon name="more" /></span><span className={styles.name}><b>{many(n, "more", "more")}</b></span>
  </button>
);

/** The streams between the places, once for each pair. */
function Streams({ layout, trips, at, lit, traced }: {
  layout: LayOut; trips: ReturnType<typeof tripsOf>; at: Scene; lit: ReadonlySet<string>; traced: string[] | undefined;
}) {
  const lines = new Map<string, { d: string; far: boolean; state: string; order: number; gave: boolean }>();
  const put = (from: string, to: string, state: string, gave = false) => {
    const way = layout.way(from, to), key = `${from}>${to}${state === "asleep" ? " asleep" : ""}`;
    if (!way || (lines.get(key)?.state === "going" && state !== "lit")) return;
    lines.set(key, { d: way.d, far: from !== "core" && /^(source|yours):/.test(to), state, order: lines.size, gave: gave || (lines.get(key)?.gave ?? false) });
  };
  for (const t of trips) {
    const begun = at.done.has(t.turn) || at.going.has(t.turn), isLit = lit.has(t.to) || at.going.has(t.turn);
    const isNext = at.next.has(t.turn);
    // Where the work will go is there from the start, as a trace that the stream then follows.
    if (!at.over) { put(t.from, t.to, "asleep"); for (const b of t.behind) put(t.to, b, "asleep"); }
    if (!begun && !isNext) continue;
    const state = (to: string) => (traced?.includes(to) ? "lit" : isLit ? "going" : begun ? "past" : "next");
    const gave = at.done.has(t.turn) && t.brings !== "nothing";
    put(t.from, t.to, state(t.to), gave);
    for (const b of t.behind) put(t.to, b, traced && !traced.includes(t.to) ? "past" : state(b), gave);
  }
  return <>{[...lines].map(([key, l]) => <path key={key} d={l.d} pathLength={1} data-state={l.state} data-gave={l.gave || undefined} data-far={l.far || undefined} />)}</>;
}

/** How wide a name is written, in the letters of the app. */
const widthOf = (() => {
  let pen: CanvasRenderingContext2D | null | undefined;
  return (name: string) => {
    if (pen === undefined) {
      pen = document.createElement("canvas").getContext("2d");
      if (pen) pen.font = `560 17px ${getComputedStyle(document.body).fontFamily}`;
    }
    return pen?.measureText(name).width ?? name.length * 8.6;
  };
})();

/** The figures of the answer around the drop. The arrow keys go from one to the next. */
function Ring({ figures, core, picked, onPick }: { figures: AnswerRef[]; core: LayOut["core"]; picked: AnswerRef | null; onPick: (f: AnswerRef | null) => void }) {
  const box = useRef<HTMLDivElement>(null), spots = ringOf(figures.length, core);
  const on = Math.max(0, figures.indexOf(picked!));
  const go = useCallback((e: KeyboardEvent) => {
    const by = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
    if (!by) return;
    e.preventDefault();
    const next = (on + by + figures.length) % figures.length;
    onPick(figures[next]!);
    box.current?.querySelectorAll("button")[next]?.focus();
  }, [on, figures, onPick]);
  return (
    <div ref={box} role="group" aria-label="The figures of the answer. Press one to see where it comes from" onKeyDown={go}>
      {figures.map((f, n) => (
        <button
          key={`${f.where}${f.start}`} type="button" className={styles.figure} data-proof={f.proof} aria-pressed={f === picked} tabIndex={n === on ? 0 : -1}
          style={{ left: spots[n]!.x, top: spots[n]!.y, "--n": n, "--from-x": `${core.x - spots[n]!.x}px`, "--from-y": `${core.y - spots[n]!.y}px` }} onClick={() => onPick(f === picked ? null : f)}
        >
          <span className="sr">{[f.text?.replace(/[,.;]$/, "") ?? "A figure kept on this computer", nameOf(f.label), PROOF[f.proof]].filter(Boolean).join(", ")}</span>
        </button>
      ))}
    </div>
  );
}
export const PROOF: Record<AnswerRef["proof"], string> = {
  service: "from a service", sum: "worked out by a sum", read: "read by the agent", you: "you said it yourself", none: "without proof",
};
