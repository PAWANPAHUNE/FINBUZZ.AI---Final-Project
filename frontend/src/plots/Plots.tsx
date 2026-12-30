import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { Link, useNavigate } from "react-router";
import type { Answer } from "../api/types";
import { isFirstToday, wasShown } from "../land/once";
import { hasWebGL, wantsStill } from "../land/view";
import { change, figure, money, percent } from "../lib/figures";
import { Icon } from "../lib/Icon";
import { Counted } from "../shell/Counted";
import { coinOf, factOf, rowsOf, words as text } from "../workspaces/cells";
import { shareAt } from "../workspaces/Glance";
import { limitsOf } from "../workspaces/Limits";
import type { Drawn, Place } from "../workspaces/types";
import { FlatPlots } from "./FlatPlots";
import { CASH, fenceOf, heightsOf, plotsOf, rowsFor, type Fence, type Plot, type Row } from "./ground";
import type { View, Words } from "./scene";
import { useTried } from "./useTried";
import styles from "./plots.module.css";

const TURN = 15, TILT = 8, BUILT = "finbuzz.plots.built";

/** What a person owns as a piece of land, and under it a change to try. */
export function Plots({ answer, place }: Drawn) {
  const plots = useMemo(() => plotsOf(answer), [answer]);
  if (!plots.some((p) => p.share > 0 && p.key !== CASH)) return <p className="quiet">No holding has a price, so there is no land to draw. The table under this says what is missing.</p>;
  return <Ground key={answer.as_of ?? ""} answer={answer} plots={plots} place={place} />;
}

function Ground({ answer, plots, place }: { answer: Answer; plots: Plot[]; place: Place }) {
  const go = useNavigate(), help = useId();
  const coin = coinOf(answer.market);
  const [symbol, setSymbol] = useState(""), [quantity, setQuantity] = useState(0);
  const tried = useTried(place.portfolio, symbol, quantity);
  // The old rows stay, so that every plot keeps its corner while the ground moves.
  const rows = useMemo(() => rowsFor(plots.map((p) => p.share)), [plots]);
  const after = tried.answer, shownIn = after ?? answer;
  const now = useMemo(() => {
    if (!after) return plots;
    const found = new Map(plotsOf(after).map((p) => [p.key, p]));
    return plots.map((p) => found.get(p.key) ?? { ...p, share: 0, gain: p.gain === null ? null : 0 });
  }, [after, plots]);
  const fence = useMemo(() => fenceOf(shownIn), [shownIn]);
  const current = useRef(now);
  current.current = now;
  const words = useMemo<Words>(() => {
    const at = (n: number) => current.current[n]!;
    const gain = (n: number) => (at(n).key === CASH ? "" : at(n).gain === null ? "cost not known" : change(at(n).gain, coin));
    return {
      name: (n) => plots[n]!.key, gain, share: (n) => percent(at(n).share),
      level: (v) => (v === 0 ? "What you paid" : change(v, coin)),
      flag: (n) => [`${at(n).key} ${percent(at(n).share)}`, gain(n) || "of your money"],
    };
  }, [plots, coin]);

  const over = now.map((p, n) => ({ ...p, n })).filter((p) => fence && p.key !== CASH && p.share > fence.most);
  const [at, setAt] = useState<number | null>(null);
  const [isFlat, setFlat] = useState(() => wantsStill() || !hasWebGL());
  const [above, setAbove] = useState(false);
  const view = useRef<View | null>(null);
  const marks = useMemo(() => (at !== null ? [at] : over.slice(0, 2).map((p) => p.n)), [at, now, fence]);
  const open = (n: number) => { if (plots[n]!.key !== CASH) void go(shareAt(plots[n]!.key, answer.market), { viewTransition: true }); };
  const shown = at ?? over[0]?.n ?? 0;
  const read = (n: number) => {
    const { key, share, gain } = now[n]!;
    const stands = key === CASH || gain === null ? "" : gain === 0 ? ", worth what you paid" : `, ${money(Math.abs(gain), coin)} ${gain > 0 ? "above" : "below"} what you paid`;
    return `${key}: ${percent(share)} of your money${stands}`;
  };
  /** What has ground. Cash of nothing has none. */
  const standing = now.flatMap((p, n) => (p.share > 0 ? [n] : []));
  const pressed = (event: KeyboardEvent) => {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    const way = ({ ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 } as Record<string, number>)[event.key];
    if (way && event.shiftKey) {
      if (event.key === "ArrowLeft" || event.key === "ArrowRight") view.current?.turn(-way * TURN); else view.current?.tilt(-way * TILT);
    } else if (way) setAt(at === null ? shown : standing[Math.min(standing.length - 1, Math.max(0, standing.indexOf(at) + way))] ?? shown);
    else if (event.key === "Home") setAt(standing[0]!);
    else if (event.key === "End") setAt(standing.at(-1)!);
    else if (event.key === "Enter" && at !== null) open(at);
    else if (event.key === "Escape") setAt(null);
    else return;
    event.preventDefault();
  };
  const unknown = rowsOf(shownIn, "Holdings").filter((r) => r.Share === null).map((r) => text(r.Symbol));
  return (
    <div className={styles.plots}>
      <p className={styles.says}>
        {read(shown)}.
        {at === null && fence && (over.length
          ? <> {over.length === 1 ? "It reaches" : `${figure(over.length)} holdings reach`} over the fence: {fence.own ? "your limit" : "a limit many people use"} is {percent(fence.most)} for one holding.</>
          : <> No holding is over {percent(fence.most)}, {fence.own ? "your limit" : "a limit many people use"} for one.</>)}
      </p>
      <div
        className={`${styles.stage} ${symbol ? styles.stays : ""}`} role="slider" tabIndex={0} aria-label="What you own, by holding" aria-describedby={help}
        aria-valuemin={0} aria-valuemax={plots.length - 1} aria-valuenow={shown} aria-valuetext={read(shown)}
        onKeyDown={pressed} onFocus={(e) => { if (at === null && e.currentTarget.matches(":focus-visible")) setAt(shown); }} onBlur={() => setAt(null)}
      >
        {isFlat
          ? <FlatPlots plots={now} rows={rows} fence={fence} words={words} heights={heightsOf(now.map((p) => p.gain ?? 0))} marks={marks} onPoint={setAt} onChoose={open} />
          : <Stage first={plots} now={now} rows={rows} fence={fence} words={words} marks={marks} view={view} onPoint={setAt} onChoose={open} onLost={() => setFlat(true)} />}
      </div>
      <p id={help} className="sr">Arrow keys go from holding to holding, Enter opens the share{isFlat ? "" : ", Shift with an arrow turns the land"}. The table under it has every figure.</p>
      {unknown.length > 0 && <p className="small why">Not in the land, because a price is missing: {unknown.join(", ")}.</p>}
      <Try answer={answer} tried={tried} symbol={symbol} quantity={quantity} onSymbol={(s) => { setSymbol(s); setQuantity(0); }} onQuantity={setQuantity}>
        {!isFlat && (
            <span className={styles.turns} role="group" aria-label="Turn the land">
              <button type="button" className="button second" onClick={() => view.current?.turn(TURN * 2)}>Turn left</button>
              <button type="button" className="button second" onClick={() => view.current?.turn(-TURN * 2)}>Turn right</button>
              <button type="button" className="button second" aria-pressed={above} onClick={() => { view.current?.look(above ? "side" : "above"); setAbove(!above); }}>{above ? "From the side" : "From above"}</button>
            </span>
        )}
      </Try>
    </div>
  );
}

/** Buy or sell in thought. The ground follows the hand; nothing is saved or ordered. */
function Try({ answer, tried, symbol, quantity, onSymbol, onQuantity, children }: {
  children: ReactNode; answer: Answer; tried: ReturnType<typeof useTried>; symbol: string; quantity: number; onSymbol: (s: string) => void; onQuantity: (n: number) => void;
}) {
  const id = useId(), held = rowsOf(answer, "Holdings").filter((r) => r.Kind === "share" && r.Quantity !== null);
  const mine = held.find((r) => r.Symbol === symbol), most = Math.max(1, Math.floor(Number(mine?.Quantity ?? 0)));
  const coin = coinOf(answer.market), after = tried.answer;
  const row = after && rowsOf(after, "Holdings").find((r) => r.Symbol === symbol);
  const limits = limitsOf(after ?? answer), kept = limits.filter((l) => l.status === "ok").length;
  // What stands in the box while a hand types: "-" is not a number yet.
  const [typed, setTyped] = useState("0");
  useEffect(() => setTyped((now) => (Number(now) === quantity && now !== "" ? now : String(quantity))), [quantity, symbol]);
  const set = (n: number) => onQuantity(Math.max(-most, Math.min(10 ** 9, Math.trunc(n) || 0)));
  const type = (said: string) => {
    setTyped(said);
    const n = Number(said.trim().replace("\u2212", "-"));
    if (said.trim() && Number.isInteger(n)) set(n);
  };
  if (!held.length) return <div className={styles.tools}>{children}</div>;
  return (
    <div className={styles.try}>
      <div className={styles.tools}>
        {children}
        <label className={styles.choose}>
          <b>Try a change</b>
          <span className="select">
            <select className="input" value={symbol} onChange={(e) => onSymbol(e.target.value)}>
              <option value="">Choose a share you hold</option>
              {held.map((r) => <option key={text(r.Symbol)} value={text(r.Symbol)}>{text(r.Symbol)}, {figure(r.Quantity)} shares</option>)}
            </select>
            <Icon name="open" />
          </span>
        </label>
      </div>
      {symbol && (
        <div className={styles.trying}>
          <div className={styles.controls}>
            <div className="field">
              <label htmlFor={`${id}-n`}>Shares to buy or sell</label>
              <input className="input n" id={`${id}-n`} inputMode="text" autoComplete="off" value={typed} onChange={(e) => type(e.target.value)} onBlur={() => setTyped(String(quantity))} />
            </div>
            <div>
              <input className={styles.slide} type="range" aria-label={`Shares of ${symbol} to sell or to buy`} min={-most} max={most} step="1" value={Math.min(most, quantity)} onChange={(e) => set(e.target.valueAsNumber)} />
              <span className={`small quiet ${styles.ends}`} aria-hidden="true"><span>Sell all {figure(most)}</span><span>Buy {figure(most)}</span></span>
            </div>
          </div>
          <dl className={styles.after} aria-live="polite" aria-busy={tried.working}>
            <div><dt>{symbol}</dt><dd className="n"><Counted value={(after ? row?.Value ?? "0" : mine?.Value) as string} show={(v) => money(v, coin)} /></dd></div>
            <div><dt>Part of your money</dt><dd className="n"><Counted value={(after ? row?.Share ?? "0" : mine?.Share) as string} show={percent} /></dd></div>
            <div><dt>Cash</dt><dd className="n"><Counted value={(after ? factOf(after, "Cash after it") : factOf(answer, "Cash"))?.value as string} show={(v) => money(v, coin)} /></dd></div>
            <div><dt>Limits kept</dt><dd className="n">{figure(kept)} of {figure(limits.length)}</dd></div>
          </dl>
        </div>
      )}
      {tried.wrong && <p className="why" role="alert">{tried.wrong.replace(/^./, (c) => c.toUpperCase()).replace(/[.!?]?$/, ".")}</p>}
      <p className={`small ${styles.more}`}>
        {quantity !== 0 && <><button type="button" className="button second small" onClick={() => onQuantity(0)}>Put it back</button> </>}
        <span>Nothing is saved and nothing is ordered.</span>
        <Link to={tried.run ? `/app/c/portfolio.what_if?result=${tried.run.id}` : "/app/c/portfolio.what_if"} viewTransition>{tried.run ? "Open this change in full" : "Try several changes, or a fall of the market"}</Link>
      </p>
    </div>
  );
}

function Stage({ first, now, rows, fence, words, marks, view, onPoint, onChoose, onLost }: {
  first: Plot[]; now: Plot[]; rows: Row[]; fence: Fence | null; words: Words; marks: number[]; view: { current: View | null };
  onPoint: (n: number | null) => void; onChoose: (n: number) => void; onLost: () => void;
}) {
  const box = useRef<HTMLDivElement>(null), heard = useRef({ point: onPoint, choose: onChoose, lost: onLost }), wanted = useRef({ marks, now, fence });
  heard.current = { point: onPoint, choose: onChoose, lost: onLost };
  wanted.current = { marks, now, fence };
  const [ready, setReady] = useState(false);
  useEffect(() => {
    let gone = false;
    const held = box.current!;
    void import("./scene").then(({ mount }) => {
      if (gone) return;
      const build = isFirstToday(BUILT);
      view.current = mount(held, held.querySelector("canvas")!, held.querySelector("svg")!, first, rows, wanted.current.fence, words, { point: (n) => heard.current.point(n), choose: (n) => heard.current.choose(n), lost: () => heard.current.lost() }, build);
      view.current.mark(wanted.current.marks);
      if (build) wasShown(BUILT);
      setReady(true);
    }).catch(() => { if (!gone) heard.current.lost(); });
    return () => { gone = true; view.current?.end(); view.current = null; };
  }, [first, rows, words, view]);
  const stands = useRef(now);
  useEffect(() => {
    if (stands.current === now) return;
    stands.current = now;
    view.current?.go(now, fence);
  }, [now, fence, view]);
  useEffect(() => view.current?.mark(marks), [marks, view]);
  return (
    <div className={styles.box} ref={box}>
      <canvas className={styles.canvas} aria-hidden="true" />
      <svg className={styles.over} aria-hidden="true" />
      {!ready && <p className={`small quiet ${styles.waits}`} role="status">Drawing the land</p>}
    </div>
  );
}
