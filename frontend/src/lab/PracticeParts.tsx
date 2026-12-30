import { useQuery } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router";
import { api } from "../api/client";
import type { Answer, Chart, Known, Run } from "../api/types";
import { Facts } from "../capability/AnswerView";
import { ChartView } from "../charts/ChartView";
import { answerOf } from "../lib/answer";
import { change, day as dayOf, figure, money } from "../lib/figures";
import { Band, Failed, Loading } from "../lib/States";
import { useAsked, type Asked } from "../workspaces/asked";
import { coinOf, factOf, rowsOf, tableOf, words, type Row } from "../workspaces/cells";
import { Glance } from "../workspaces/Glance";
import { fullAt, Limited, NoAnswer } from "../workspaces/Panels";
import { bare, isReplay, sharesOf, type Account } from "./practiceData";
import { Follow, NotStarted, Outcome, usePress, type Pressed } from "./PracticeRun";
import styles from "./practice.module.css";

/* What stands behind the words of the page Practice, and what it asks a person before an order. */

const ALLOW = "risk.allow_orders";
const WHY_ALLOW = "To practise with virtual money";
/** No link: the page of a share shows its prices of today. */
const NO_LINK = "NONE";

/** Something that changes with the day moves a little when the day turns, and never when it is first
 *  shown. Two names of one movement, because a movement begins anew only under another name. */
function Turning({ on, children }: { on: string; children: ReactNode }) {
  const turns = useRef(0), before = useRef(on);
  if (on !== before.current) { turns.current++; before.current = on; }
  const way = turns.current === 0 ? "" : turns.current % 2 ? styles.turn : styles.turnAgain;
  return <div className={`stack ${styles.turning} ${way}`}>{children}</div>;
}

const STOPS: Record<string, { field: string; says: string; press: string }> = {
  unnamed_split: { field: "real_moves", says: "Look at the price on the chart. If it really moved so much in a day, say so.", press: "It really moved so much" },
  prices_not_there: { field: "gone", says: "If the share left the exchange, go on without its price. It stays in the account at its last one.", press: "Go on without its price" },
};

/** What came of the day, and the press that helps where it could not go on by itself. */
export function DayDone({ run, day, onNext }: { run: Run; day: Pressed; onNext: (more: Record<string, unknown>) => void }) {
  const answer = answerOf(run), names = (answer?.data.names as string[] | undefined) ?? [];
  const stop = names.length ? STOPS[answer?.reason_code ?? ""] : undefined;
  return (
    <Outcome run={run}>
      {stop && <div className="row"><p className="small">{stop.says}</p><button type="button" className="button second" aria-disabled={day.busy} onClick={() => onNext({ [stop.field]: names })}>{stop.press}<span className="sr">: {names.join(", ")}</span></button></div>}
    </Outcome>
  );
}

/** Orders are stopped until a person allows them. One press asks; the yes is given to exactly that. */
export function Allow() {
  const about = useQuery({ queryKey: ["shell"], queryFn: api.shell });
  const allow = usePress();
  // A question that is still open stands under "from before". A second one would only pile up.
  const runs = useQuery({ queryKey: ["runs"], queryFn: api.runs });
  const asked = (runs.data ?? []).some((r) => r.ref === ALLOW && r.status === "paused");
  const stop = about.data?.stop;
  if (!stop || (stop === "open" && !allow.id)) return null;
  if (stop === "open") return null;
  return (
    <>
      {!allow.id && !asked && (
        <Band icon="stop" action={<button type="button" className="button" aria-disabled={allow.busy} onClick={() => allow.press({ capability: ALLOW, sent: { reason: WHY_ALLOW } })}>Allow orders</button>}>
          <p><strong>{stop === "never set" ? "Before your first order, allow orders." : "Orders are stopped, also practice orders."}</strong> It means virtual orders only: no broker is connected, so nothing can be bought for real money. The <Link to="/app/settings/stop" viewTransition>stop switch</Link> takes it back at any time.</p>
        </Band>
      )}
      <NotStarted error={allow.error} />
      {allow.id && <Follow key={allow.id} pressed={allow} says="Asking you" />}
    </>
  );
}

const OWN_RUNS = /^practice\./;

/** A question of a run from before the page was loaded, such as a ticket whose condition held. */
export function Left({ followed }: { followed: string }) {
  const runs = useQuery({ queryKey: ["runs"], queryFn: api.runs });
  // Those that this page started itself are followed at their own press.
  const [opened] = useState(() => Date.now());
  const open = (runs.data ?? []).filter((r) => r.status === "paused" && r.reason_code === "approval" && (OWN_RUNS.test(r.ref) || r.ref === ALLOW) && r.id !== followed && Date.parse(r.created_at) < opened);
  // One that is answered stays until its answer is read.
  const [seen, setSeen] = useState<string[]>([]);
  const ids = open.map((r) => r.id), titles = Object.fromEntries((runs.data ?? []).map((r) => [r.id, r.title]));
  useEffect(() => { if (ids.some((id) => !seen.includes(id))) setSeen((was) => [...new Set([...was, ...ids])]); }, [ids.join()]);
  return <>{seen.map((id) => <Waiting key={id} id={id} title={titles[id] ?? ""} />)}</>;
}

function Waiting({ id, title }: { id: string; title: string }) {
  const pressed = usePress();
  return (
    <section className="stack" aria-label="A question from before">
      <p className="small quiet">Still open from before: <Link to={`/app/runs/${id}`} viewTransition>{title || "a run"}</Link></p>
      <Follow pressed={{ id, over: pressed.over }} says="Going on" />
    </section>
  );
}

export function AboutAccount({ account }: { account: Account }) {
  const past = isReplay(account);
  return (
    <>
      <p><b>{past ? "A replay proves nothing" : "Virtual money, real prices"}</b></p>
      {past
        ? <p>{account.is_hidden && !account.has_ended ? "You may know the market of that time even without its name" : "You may remember how it went on"}, so its result says nothing about a way to trade. It is never counted with your other accounts.</p>
        : <p>Nothing is sent to a broker. No broker is connected.</p>}
      <p>An order is filled at the opening price of its day plus 0.05%, less the charges.</p>
    </>
  );
}

/** A chart keeps the period that it shows. With this as its key it begins anew with each evening, so
 *  the new day is in sight. */
const onItsDay = (chart: Chart) => `${chart.title} ${String(chart.x.at(-1))}`;

// ---------- The market of that evening ----------

/** The market as it was known on that evening, or one share of it. */
export function Market({ account, called, symbol, onLook }: { account: Account; called: string; symbol: string; onLook: (share: string) => void }) {
  const whole = useAsked({ capability: "practice.look", given: { account: called } });
  const one = useAsked(symbol ? { capability: "practice.look", given: { account: called, symbol } } : null);
  const shown = symbol ? one : whole;
  const all = sharesOf(whole.run && answerOf(whole.run));
  const name = all.find(([s]) => s === symbol)?.[1];
  const past = isReplay(account);
  // Chosen in a long list, a share must be in sight. Not when the page opens with one.
  const title = useRef<HTMLHeadingElement>(null), before = useRef(symbol);
  useEffect(() => {
    if (before.current === symbol) return;
    before.current = symbol;
    title.current?.focus({ preventScroll: true });
    title.current?.scrollIntoView({ block: "nearest" });
  }, [symbol]);
  return (
    <div className="stack">
      <div className="head">
        <div><h2 ref={title} tabIndex={-1} className={styles.shown}>{symbol || (past ? "The market on that evening" : "The market")}</h2>{name && name !== symbol && <p className="quiet">{name}</p>}</div>
        <div className="row">
          {symbol && <button type="button" className="button bare" onClick={() => onLook("")}>All shares</button>}
          <Choose all={all} hint={account.is_hidden ? "Letter, such as A" : "Symbol, such as TCS"} onLook={onLook} />
        </div>
      </div>
      <div className={symbol ? "stack" : styles.look}>
        <div className={styles.chart}>
          <Shown asked={shown} what={symbol ? `Looking up ${symbol}` : "Looking up the market"}>
            {(found) => (
              <Turning on={String(found.data.day)}>
                <p>{bare(found.headline)}</p>
                {found.charts.map((c) => <ChartView key={onItsDay(c)} chart={c} known={found.status as Known} level="h3" />)}
                {symbol && <Facts facts={found.facts.filter((f) => OF_A_SHARE.includes(f.label))} known={found.status as Known} market={found.market} />}
              </Turning>
            )}
          </Shown>
        </div>
        {!symbol && <div className={styles.beside}><Shown asked={whole} what="Reading the shares" quiet>{(found) => <Shares answer={found} onLook={onLook} />}</Shown></div>}
      </div>
      {past && !account.is_hidden && <p className="small quiet">Prices, names and members of the index as they were known on that evening. The level of an old price can be lower than it was then, because the source corrects it for later bonus shares. The moves in percent are right.</p>}
    </div>
  );
}
const OF_A_SHARE = ["In a month", "Highest on the chart", "Lowest on the chart", "Shares you hold", "Paid for one"];

/** An answer when it is there; before it, what is going on. While it is renewed the old one stays. */
function Shown({ asked, what, quiet = false, children }: { asked: Asked; what: string; quiet?: boolean; children: (answer: Answer) => ReactNode }) {
  const { run, state, error, again } = asked;
  const answer = run && answerOf(run);
  if (answer) return <>{error && <Failed error={error} again={again} />}{answer.status !== "ok" && <Limited answer={answer} />}{children(answer)}</>;
  if (quiet) return null;
  if (run) return <NoAnswer run={run} />;
  if (state === "failed" && error) return <Failed error={error} again={again} />;
  if (state === "missing") return <p className="quiet">This is not built into this Finbuzz yet.</p>;
  return <Slow what={what} />;
}

const Slow = ({ what }: { what: string }) => <Loading what={`${what}. The first look at a year can take a minute, because a source is asked for its prices.`} />;

/** Any share by its symbol, with those of the index to choose from. */
function Choose({ all, hint, onLook }: { all: [string, string][]; hint: string; onLook: (share: string) => void }) {
  const id = useId(), [text, setText] = useState("");
  return (
    <form className="row" role="search" aria-label="Look at a share" onSubmit={(e) => { e.preventDefault(); const share = text.trim().toUpperCase(); if (share) { onLook(share); setText(""); } }}>
      <input className={`input ${styles.symbol}`} list={`${id}-all`} value={text} aria-label="Symbol of a share" placeholder={hint} autoComplete="off" autoCapitalize="characters" spellCheck={false} onChange={(e) => setText(e.target.value)} />
      <datalist id={`${id}-all`}>{all.map(([symbol, name]) => <option key={symbol} value={symbol}>{name}</option>)}</datalist>
      <button className="button second" aria-disabled={!text.trim()}>Look at it</button>
    </form>
  );
}

const inPercent = (value: Row[string] | undefined) => (value === null || value === undefined ? <span className="unknown">not known</span> : <span className={Number(value) > 0 ? "gain" : Number(value) < 0 ? "loss" : undefined}>{change(value, "%")}</span>);

/** The shares of the index, the day's best first. A press opens one with its chart and an order. */
function Shares({ answer, onLook }: { answer: Answer; onLook: (share: string) => void }) {
  const rows = rowsOf(answer, "Its shares");
  if (!rows.length) return <p className="quiet">Which shares were in the index is not known. Type a symbol to look at one.</p>;
  return (
    <>
      <h3>Choose a share to order</h3>
      <div className={`t-wrap ${styles.shares}`} tabIndex={0} role="region" aria-label="Shares of the index">
        <table className="t">
          <thead><tr><th scope="col">Share</th><th scope="col" className="n">That day</th><th scope="col" className="n">In a month</th></tr></thead>
          <tbody>
            {rows.map((r) => {
              const share = words(r.Symbol ?? r.Share);
              return (
                <tr key={share}>
                  <th scope="row"><button type="button" className={styles.pick} onClick={() => onLook(share)}><strong>{share}</strong>{words(r.Name) !== share && <small>{words(r.Name)}</small>}</button></th>
                  <td className="n">{inPercent(r["That day"])}</td><td className="n">{inPercent(r["In a month"])}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}

// ---------- What the account holds ----------

export function Holds({ account, called, onLook }: { account: Account; called: string; onLook: (share: string) => void }) {
  const asked = useAsked({ capability: "practice.account", given: { account: called } });
  const past = isReplay(account);
  return (
    <div className="stack">
      <div className="head"><p className="quiet">{past ? "All of it on that evening." : "All of it on the last finished day."}</p>{asked.run && answerOf(asked.run) && <Link className="small" to={fullAt(asked.run)} viewTransition>Open in full<span className="sr">: what the account holds</span></Link>}</div>
      <Shown asked={asked} what="Reading the account">
        {(answer) => {
          const held = rowsOf(answer, "Shares held"), chart = valueOf(answer);
          const waits = tableOf(answer, "Orders that wait"), tickets = tableOf(answer, "Tickets");
          return (
            <>
              <Facts facts={["Change since the start", "Change since the start in percent", "Money", "Charges paid", "Dividends received"].flatMap((label) => factOf(answer, label) ?? [])} known={answer.status as Known} market={answer.market} />
              {held.length > 0
                ? <Held rows={held} market={account.market} onLook={account.has_ended ? undefined : onLook} />
                : <p className="quiet">It holds no shares.{!account.has_ended && " Choose one in the sentence above and place an order."}</p>}
              {waits && waits.rows.length > 0 && <Waits title="Orders that wait" rows={rowsOf(answer, "Orders that wait")} what="Order" />}
              {tickets && tickets.rows.length > 0 && <Waits title="Tickets" rows={rowsOf(answer, "Tickets")} what="Then" />}
              {chart && chart.x.length > 1 && <ChartView key={onItsDay(chart)} chart={chart} known={answer.status as Known} level="h3" />}
            </>
          );
        }}
      </Shown>
    </div>
  );
}

/** Without the line of the money alone, which would press the other one flat. */
function valueOf(answer: Answer) {
  const chart = answer.charts.find((c) => c.title === "Value on each day"), worth = chart?.series["Money and shares"];
  return chart && worth ? { ...chart, series: { "Money and shares": worth } } : chart;
}

function Held({ rows, market, onLook }: { rows: Row[]; market: string; onLook: ((share: string) => void) | undefined }) {
  const coin = coinOf(market);
  return (
    <div className="t-wrap" tabIndex={0} role="region" aria-label="Shares held">
      <table className="t">
        <caption>Shares held</caption>
        <thead><tr>{["Share", "Number", "Paid for one", "Last close", "Worth", "Gain before charges"].map((name, n) => <th scope="col" key={name} className={n ? "n" : undefined}>{name}</th>)}</tr></thead>
        <tbody>
          {rows.map((r) => {
            const share = words(r.Symbol ?? r.Share);
            return (
              <tr key={share}>
                <th scope="row">{onLook ? <button type="button" className={styles.pick} onClick={() => onLook(share)}><strong>{share}</strong></button> : share}</th>
                <td className="n">{figure(r.Shares)}</td><td className="n">{money(r["Paid for one"], coin)}</td><td className="n">{money(r["Last close"], coin)}</td><td className="n">{money(r.Worth, coin)}</td>
                <td className="n"><span className={Number(r["Gain before charges"]) > 0 ? "gain" : Number(r["Gain before charges"]) < 0 ? "loss" : undefined}>{change(r["Gain before charges"], coin)}</span></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

const STILL = /^(waits|filled in part)/;

/** Orders and tickets that are still open, each with the press that takes it back. */
function Waits({ title, rows, what }: { title: string; rows: Row[]; what: "Order" | "Then" }) {
  const cancel = usePress();
  const [which, setWhich] = useState("");
  return (
    <section className="stack" aria-label={title}>
      <h3>{title}</h3>
      <ul className={`lines ${styles.waits}`}>
        {rows.map((r) => {
          const number = words(r.Number), wish = words(r[what]);
          return (
            <li key={number}>
              <span><span className="yours">{wish[0]?.toUpperCase()}{wish.slice(1)}</span>{r.When && <> when {words(r.When)}</>}<br /><span className="small quiet">{words(r.State)}{r.Until && !words(r.Until).startsWith("you") && ` until ${dayOf(words(r.Until))}`}{r.Why && `: ${words(r.Why)}`}</span></span>
              {STILL.test(words(r.State)) && <button type="button" className="button second" aria-disabled={cancel.busy} onClick={() => { setWhich(number); cancel.press({ capability: "practice.cancel", given: { number } }); }}>Cancel<span className="sr"> {wish}</span></button>}
              {which === number && <div className={styles.under}><NotStarted error={cancel.error} />{cancel.id && <Follow key={cancel.id} pressed={cancel} says="Taking it back" />}</div>}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

// ---------- How it went ----------

const REVIEW = ["It really began on", "It really ended on", "Result", "Charges", "Largest fall", "Orders the check refused", "Trades with a written reason"];
const TABLES = ["What was hidden", "Beside doing nothing clever", "Each trade and why", "Your own rules", "Orders that were refused"];

export function Review({ answer }: { answer: Answer }) {
  const known = answer.status as Known;
  return (
    <>
      <p className={styles.said}>{bare(answer.headline)}</p>
      <Facts facts={REVIEW.flatMap((label) => factOf(answer, label) ?? [])} known={known} market={answer.market} />
      {answer.charts.filter((c) => c.x.length > 1).map((c) => <ChartView key={onItsDay(c)} chart={c} known={known} level="h3" />)}
      {TABLES.flatMap((title) => tableOf(answer, title) ?? []).map((table) => (
        <section key={table.title} className="stack"><h3>{table.title}</h3><Glance table={table} market={NO_LINK} most={20} known={known} /></section>
      ))}
    </>
  );
}

// ---------- The end ----------

export function End({ account, called }: { account: Account; called: string }) {
  const [sure, setSure] = useState(false);
  const end = usePress();
  const hidden = account.is_hidden;
  const title = useRef<HTMLHeadingElement>(null);
  useEffect(() => { if (sure) title.current?.focus(); }, [sure]);
  return (
    <div className="stack">
      {sure
        ? (
          <section className="approval" aria-labelledby="end-replay">
            <header><h2 id="end-replay" className="as-h3" tabIndex={-1} ref={title}>End this replay?</h2></header>
            <div className="inside"><p>{hidden ? "You are then told which shares and which time it was. " : ""}No order and no further day is possible after it. What you did stays, and you can look at it again.</p></div>
            <footer><button type="button" className="button" aria-disabled={end.busy} onClick={() => end.press({ capability: "practice.finish", given: { account: called } })}>Yes, end it</button><button type="button" className="button second" onClick={() => setSure(false)}>No, go on</button></footer>
          </section>
        )
        : <div className="row"><p>{hidden ? "The names and the time stay hidden until you end it." : "After it no order and no further day is possible."}</p><button type="button" className="button second" onClick={() => setSure(true)}>{hidden ? "End it and show me what it was" : "End this replay"}</button></div>}
      <NotStarted error={end.error} />
      {end.id && <Follow key={end.id} pressed={end} says="Looking back" />}
    </div>
  );
}
