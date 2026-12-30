import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Link } from "react-router";
import { api } from "../api/client";
import { coming } from "../land/arrival";
import { isFirstToday, wasShown } from "../land/once";
import { hasWebGL, wantsStill } from "../land/view";
import { change, day, moment } from "../lib/figures";
import { Icon } from "../lib/Icon";
import { Empty, Failed, Loading } from "../lib/States";
import { useRun } from "../lib/useRun";
import { RELIEF, useRelief } from "./api";
import { extreme, landOf, step, type Land, type Place, type ReliefData } from "./field";
import { FlatMap } from "./FlatMap";
import { formOf, roomOf, SIDE } from "./form";
import { short } from "./labels";
import type { View, Words } from "./scene";
import styles from "./tour.module.css";

export const ROTATION = "sectors.rotation";
/** The same question that the page Market asks, so both share its answer. */
const GIVEN = { index: "NIFTY50" };
const TURN = 15, TILT = 8;

/** The course of every sector against the Nifty 50 as a land that can be turned. Without its figures
 *  it draws nothing. `onOpen`: what a chosen sector does. */
export function Relief({ level: Heading = "h2", chosen, onOpen }: { level?: "h2" | "h3"; /** The sector whose page this is. */ chosen?: string; onOpen: (symbol: string) => void }) {
  const { data, error, refetch } = useRelief();
  const title = useId();
  return (
    <div role="group" aria-labelledby={title} className={`${styles.relief} ${chosen ? styles.beside : ""}`}>
      <div className="head">
        <Heading id={title}>Sectors against the Nifty 50</Heading>
        <span className="row">
          {data?.status === "stale" && <span className="chip doubt"><Icon name="clock" />Old figures</span>}
          {data?.made_up && <span className="chip made-up">Made-up data</span>}
        </span>
      </div>
      {error ? <Failed error={error} again={() => void refetch()} />
        : !data ? <Loading what="Reading the sectors" />
        : data.status === "none" ? <None why={data.reason} />
        : <Drawn key={data.run} data={data} title={title} chosen={chosen} onOpen={onOpen} />}
    </div>
  );
}

/** What the margin beside a relief says. */
export function AboutRelief() {
  const { data } = useRelief();
  return (
    <>
      <p><b>How to read it</b></p>
      <p>Each place is one sector in one week. Its height says how much more, or less, the sector gained than the Nifty 50 in the three months before.</p>
      <p>Between two places the land is only drawn through.</p>
      {data?.day && <p>Closing prices up to {day(data.day)}, from {data.sources.join(" and ")}, read {moment(data.retrieved_at)}.</p>}
      {data && data.left_out.length > 0 && <p>Without three months of prices: {data.left_out.join(", ")}.</p>}
      {data?.run && <p><Link to={`/app/c/${ROTATION}?result=${data.run}`} viewTransition>The whole answer</Link></p>}
      {data?.status === "stale" && <Again />}
    </>
  );
}

function None({ why }: { why: string }) {
  return (
    <Empty title={`${why}.`}>
      <p>Finbuzz compares the sector indices with the Nifty 50, week by week. The first time takes a few minutes, because it reads the prices of many shares.</p>
      <Work says="Work out the sectors" />
    </Empty>
  );
}

const Again = () => <div><Work says="Work it out again" bare /></div>;

/** Starts the service and says how far it is. The land appears by itself. */
function Work({ says, bare }: { says: string; bare?: boolean }) {
  const [run, setRun] = useState(""), [wrong, setWrong] = useState("");
  const start = async () => {
    setWrong("");
    try {
      setRun((await api.start(ROTATION, GIVEN)).id);
    } catch (error) {
      setWrong((error as Error).message);
    }
  };
  if (run) return <Working id={run} again={() => setRun("")} />;
  return (
    <>
      <button type="button" className={`button ${bare ? "second small" : ""}`} onClick={() => void start()}>{says}</button>
      {wrong && <p className="why" role="alert">{wrong}.</p>}
    </>
  );
}

function Working({ id, again }: { id: string; again: () => void }) {
  const queries = useQueryClient(), { run, line, error } = useRun(id);
  const over = line === "over";
  useEffect(() => { if (over) { void queries.invalidateQueries({ queryKey: RELIEF }); void queries.invalidateQueries({ queryKey: ["runs"] }); } }, [over, queries]);
  if (error) return <p className="why" role="alert">{error.message}</p>;
  if (over && !run?.has_answer) return <p className="why" role="alert">{run?.reason || run?.state}. <button type="button" className="button bare small" onClick={again}>Try again</button></p>;
  return (
    <div className={`${styles.working} is-running`} role="status">
      <p className="small">{over ? "Reading the figures" : run?.progress || "Working it out"}</p><span className="ladder" />
    </div>
  );
}

// ---------- The picture ----------

/** Once a day the land grows week by week before one's eyes, and always when one comes in by the
 *  sign-in page. At every other visit it stands there. */
const BUILT = "finbuzz.land.built", FIRST_MS = 2200, AGAIN_MS = 5000;

const signed = (v: number) => change(v, "%");

function wordsOf(data: ReliefData, land: Land): Words {
  return {
    sectors: data.sectors.map((s) => s.name), weeks: data.weeks,
    say: ({ sector, week }) => ({ head: `${short(data.sectors[sector]!.name)} ${signed(land.at(sector, week))}`, under: `week to ${day(data.weeks[week]!).replace(/ \d{4}$/, "")}` }),
    level: (v) => (v === 0 ? "Nifty 50" : signed(v)),
  };
}

function Drawn({ data, title, chosen, onOpen }: { data: ReliefData; title: string; chosen: string | undefined; onOpen: (symbol: string) => void }) {
  const land = useMemo(() => landOf(data.sectors.map((s) => s.ahead)), [data]);
  const words = useMemo(() => wordsOf(data, land), [data, land]);
  const last = land.weeks - 1;
  const best = extreme(land, last, 1), worst = extreme(land, last, -1);
  const own = data.sectors.findIndex((s) => s.symbol === chosen), its = useMemo<Place | null>(() => (own < 0 || Number.isNaN(land.at(own, last)) ? null : { sector: own, week: last }), [own, land, last]);
  const [at, setAt] = useState<Place | null>(null);
  const [isFlat, setFlat] = useState(() => wantsStill() || !hasWebGL());
  const [broken, setBroken] = useState(false);
  const [above, setAbove] = useState(false);
  const [table, setTable] = useState(false);
  /** The newest week that stands while the land grows. */
  const [grows, setGrows] = useState<number | null>(null);
  const view = useRef<View | null>(null), figures = useRef<HTMLDivElement>(null);
  const help = useId();
  // While nobody points, the chosen sector has its pin, or the highest and the lowest of the newest week.
  const marks = useMemo(() => (at ?? its ? [(at ?? its)!] : [best, worst].filter((p): p is Place => !!p)), [at, its, data]);
  const open = (place: Place) => onOpen(data.sectors[place.sector]!.symbol);
  const read = (place: Place) => `${data.sectors[place.sector]!.name}, week to ${day(data.weeks[place.week]!)}: ${told(land.at(place.sector, place.week))}`;

  const pressed = (event: KeyboardEvent) => {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    const arrow = ({ ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] } as Record<string, [number, number]>)[event.key];
    const from = at ?? best;
    if (arrow && event.shiftKey) {
      view.current?.turn(-arrow[0] * TURN);
      view.current?.tilt(-arrow[1] * TILT);
    } else if (arrow && from) {
      const way = view.current?.way(...arrow) ?? { sector: arrow[0], week: arrow[1] };
      setAt(at ? step(land, from, way.sector, way.week) : from);
    } else if (event.key === "Home" && from) setAt(first(land, from.sector));
    else if (event.key === "End" && from) setAt({ sector: from.sector, week: last });
    else if (event.key === "Enter" && at) open(at);
    else if (event.key === "Escape") setAt(null);
    else if (event.key === "t" || event.key === "T") show(!table);
    else return;
    event.preventDefault();
  };
  const show = (on: boolean) => {
    setTable(on);
    if (on) requestAnimationFrame(() => figures.current?.focus());
  };
  const shown = at ?? its ?? best;
  if (!shown) return <Empty title="No sector has a figure for the newest week." />;
  return (
    <>
      <p className={styles.says}>
        {grows !== null ? `The week to ${day(data.weeks[grows]!)}` : read(shown)}.{grows === null && !at && !its && worst && <> Lowest is {data.sectors[worst.sector]!.name} with {signed(land.at(worst.sector, last))}.</>}
      </p>
      <div
        className={`${styles.stage} ${isFlat ? styles.isFlat : ""}`} role="slider" tabIndex={0} aria-label="Sectors against the Nifty 50, by week" aria-describedby={help}
        aria-valuemin={0} aria-valuemax={land.sectors * land.weeks - 1} aria-valuenow={shown.sector * land.weeks + shown.week} aria-valuetext={read(shown)}
        onKeyDown={pressed} onFocus={(e) => { if (!at && e.currentTarget.matches(":focus-visible")) setAt(best); }} onBlur={() => setAt(null)}
      >
        {isFlat
          ? <FlatMap land={land} words={words} marks={marks} onPoint={setAt} onChoose={open} />
          : <Stage land={land} words={words} marks={marks} view={view} onWeek={setGrows} onPoint={setAt} onChoose={open} onLost={() => { setFlat(true); setBroken(true); }} />}
      </div>
      <p id={help} className="sr">Arrow keys go from sector to sector and from week to week. Enter opens the sector, T shows all figures{isFlat ? "" : ", Shift with an arrow turns the land"}.</p>
      <div className={styles.tools}>
        {!isFlat && (
          <span className="row" role="group" aria-label="Turn the land">
            <button type="button" className="button second" onClick={() => view.current?.turn(TURN * 2)}>Turn left</button>
            <button type="button" className="button second" onClick={() => view.current?.turn(-TURN * 2)}>Turn right</button>
            <button type="button" className="button second" aria-pressed={above} onClick={() => { view.current?.look(above ? "side" : "above"); setAbove(!above); }}>{above ? "From the side" : "From above"}</button>
            <button type="button" className="button second" onClick={() => view.current?.build(AGAIN_MS)}>Week by week</button>
          </span>
        )}
        <button type="button" className="button second" aria-expanded={table} onClick={() => show(!table)}><Icon name="table" />Figures</button>
        {(at || !its) && <button type="button" className="button bare" onMouseDown={(e) => e.preventDefault()} onClick={() => open(shown)}>Open {data.sectors[shown.sector]!.name}</button>}
      </div>
      {broken && <p className="small quiet" role="status">This browser could not draw the land in three dimensions. This is the same land from above.</p>}
      {table && <div ref={figures} tabIndex={-1} className={styles.figures}><Figures data={data} titleId={title} land={land} /></div>}
    </>
  );
}

const told = (v: number) => (v === 0 ? "level with the Nifty 50" : `${signed(v)} against the Nifty 50`);

function first(land: Land, sector: number): Place {
  const start = { sector, week: 0 };
  return Number.isNaN(land.at(sector, 0)) ? step(land, start, 0, 1) : start;
}

/** How far from the screen the land begins to load, so that it stands when one comes to it. */
const NEAR = "400px";

/** Calls back once, when the box comes near the screen. */
function whenNear(box: Element, act: () => void): () => void {
  if (typeof IntersectionObserver === "undefined") { act(); return () => {}; }
  const watch = new IntersectionObserver((seen) => {
    if (!seen.some((s) => s.isIntersecting)) return;
    watch.disconnect();
    act();
  }, { rootMargin: NEAR });
  watch.observe(box);
  return () => watch.disconnect();
}

/** The canvas and the words over it. three.js comes when the first one is near the screen. */
function Stage({ land, words, marks, view, onWeek, onPoint, onChoose, onLost }: {
  land: Land; words: Words; marks: Place[]; view: { current: View | null }; onWeek: (week: number | null) => void; onPoint: (p: Place | null) => void; onChoose: (p: Place) => void; onLost: () => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const heard = useRef({ point: onPoint, choose: onChoose, lost: onLost });
  heard.current = { point: onPoint, choose: onChoose, lost: onLost };
  const wanted = useRef(marks);
  wanted.current = marks;
  const [ready, setReady] = useState(false);
  useEffect(() => {
    let gone = false;
    const held = box.current!, flight = coming();
    const draw = async () => {
      try {
        const { mount } = await import("./scene");
        const form = formOf(land), build = flight || isFirstToday(BUILT) ? FIRST_MS : 0;
        await flight?.land({ box: held, points: form.points, room: roomOf, seen: SIDE, zero: -form.middle * form.scale, floor: (form.floor - form.middle) * form.scale });
        if (gone) return;
        const [canvas, svg] = [held.querySelector("canvas")!, held.querySelector("svg")!];
        view.current = mount(held, canvas, svg, land, words, { point: (p) => heard.current.point(p), choose: (p) => heard.current.choose(p), lost: () => heard.current.lost() }, { build, week: onWeek });
        view.current.mark(wanted.current);
        if (build) wasShown(BUILT);
        setReady(true);
        flight?.over();
      } catch {
        flight?.over();
        if (!gone) heard.current.lost();
      }
    };
    const leave = whenNear(held, () => void draw());
    return () => { gone = true; leave(); view.current?.end(); view.current = null; };
  }, [land, words, view, onWeek]);
  useEffect(() => view.current?.mark(marks), [marks, view]);
  return (
    <div className={styles.box} ref={box}>
      <canvas className={styles.canvas} aria-hidden="true" />
      <svg className={styles.over} aria-hidden="true" />
      {!ready && !coming() && <p className={`small quiet ${styles.waits}`} role="status">Drawing the land</p>}
    </div>
  );
}

const TONES = ["l2", "l1", "z", "g1", "g2"] as const;

/** Every height, the newest week first. */
function Figures({ data, titleId, land }: { data: ReliefData; titleId: string; land: Land }) {
  const most = Math.max(land.high, -land.low);
  const tone = (v: number) => TONES[v <= -most / 2 ? 0 : v < 0 ? 1 : v === 0 ? 2 : v < most / 2 ? 3 : 4];
  const weeks = data.weeks.map((w, n) => ({ w, n })).reverse();
  return (
    <>
      <div className={`t-wrap ${styles.frame}`} tabIndex={0} role="region" aria-labelledby={titleId}>
        <table className="t heat" aria-labelledby={titleId}>
          <thead><tr><th scope="col">Week to</th>{data.sectors.map((s) => <th scope="col" className="n" key={s.symbol}>{short(s.name)}</th>)}</tr></thead>
          <tbody>
            {weeks.map(({ w, n }) => (
              <tr key={w}>
                <th scope="row" className={styles.day}>{day(w)}</th>
                {data.sectors.map((s) => { const v = s.ahead[n]; return v === null || v === undefined ? <td key={s.symbol} className="unknown">not known</td> : <td key={s.symbol} className={`n ${tone(v)}`}>{signed(v)}</td>; })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="small quiet">Gain of the sector over 63 trading days, less that of the Nifty 50. The stronger the colour, the further from it.</p>
    </>
  );
}
