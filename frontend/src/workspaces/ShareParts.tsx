import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { api } from "../api/client";
import type { Answer, Chart, Fact, Mark, Value } from "../api/types";
import { Facts } from "../capability/AnswerView";
import { GivenForm } from "../capability/GivenForm";
import { isNumber } from "../capability/words";
import { ChartView } from "../charts/ChartView";
import { answerOf } from "../lib/answer";
import { day, figure } from "../lib/figures";
import { Icon } from "../lib/Icon";
import { Failed, Loading } from "../lib/States";
import { useUrlState } from "../lib/useUrlState";
import { today, useAsked } from "./asked";
import { inMoney, rowsOf, tableOf, words, type Row } from "./cells";
import { Glance } from "./Glance";
import type { Drawn, Place } from "./types";
import styles from "./workspaces.module.css";

const SYMBOL = /^[A-Z0-9][A-Z0-9&.^=_-]{0,39}$/;
const MARKETS = { IN: "INR", US: "USD" } as const;

export const marketOf = ({ url }: Pick<Place, "url">): keyof typeof MARKETS => (url.get("market") === "US" ? "US" : "IN");
/** The inputs of most services leave India out, because it is the usual one. */
export const inMarket = (place: Place): { market?: string } => (marketOf(place) === "US" ? { market: "US" } : {});

/** What the page and its title call it. An address can hold anything, so it is looked at first. */
export const symbolOf = (key: string): string | null => {
  const symbol = key.trim().toUpperCase();
  return SYMBOL.test(symbol) ? symbol : null;
};

const BACK = { 1: "1 year", 3: "3 years", 10: "10 years" };

/** The first day, so many years ago. One year is what the service takes by itself. */
export function since({ url }: Place): { start?: string } {
  const years = Number(url.get("years"));
  return years === 3 || years === 10 ? { start: `${Number(today().slice(0, 4)) - years}${today().slice(4).replace("-02-29", "-02-28")}` } : {};
}

/** One of `data.ideas` of journal.ideas. */
export interface Idea {
  id: string;
  symbol: string;
  market: string;
  kind: string;
  status: string;
  statement: string;
  short: boolean;
  bought: number | string;
  quantity: number | string;
  average_entry: Value;
  planned_entry: Value;
  stop: Value;
  target: Value;
  opened_on: string | null;
  closed_on: string | null;
  close_reason: string | null;
  next_review: string | null;
  about: { reasons: string[]; wrong_if: string[] };
}

const OVER = ["closed", "invalidated"];
export const ideasOf = (answer: Answer | null | undefined): Idea[] => (answer?.data.ideas as Idea[] | undefined) ?? [];
const running = (ideas: Idea[]) => ideas.filter((i) => !OVER.includes(i.status));

/** The prices with what is the person's own on them: days of trades, stop, target, planned entry. */
export function PriceChart({ answer, place }: Drawn) {
  const journal = useAsked({ capability: "journal.ideas", given: { symbol: place.key } });
  const ideas = ideasOf(journal.run && answerOf(journal.run)).filter((i) => i.market === answer.market);
  const chart = candles(answer, ideas);
  return (
    <>
      {chart ? <ChartView chart={chart} known={answer.status} level="h3" /> : <p className="quiet">{answer.headline}</p>}
      <LookBack />
    </>
  );
}

function LookBack() {
  const [years, look] = useUrlState("years", "1");
  return (
    <div className="row" role="group" aria-label="How far back the prices go">
      <span className="small quiet">Read the prices of</span>
      {Object.entries(BACK).map(([n, says]) => (
        <button type="button" key={n} className={`button ${years === n ? "second" : "bare"}`} aria-pressed={years === n} onClick={() => look(n)}>{says}</button>
      ))}
    </div>
  );
}

const DAILY = "Every day, newest first";

export function candles(answer: Answer, ideas: Idea[]): Chart | null {
  const table = tableOf(answer, DAILY);
  if (!table?.rows.length) return null;
  const rows = rowsOf(answer, DAILY).reverse(), days = rows.map((r) => words(r.Day));
  const row = (name: string) => rows.map((r) => r[name] ?? null);
  return {
    title: "Day by day", kind: "candles", x: days, unit: table.units[table.columns.indexOf("Close")] ?? "",
    series: { open: row("Open"), high: row("High"), low: row("Low"), close: row("Close"), volume: row("Volume") },
    marks: marksOf(ideas, days),
  };
}

/** A day without trading has no candle: then the mark stands on the next one that has. */
function marksOf(ideas: Idea[], days: string[]): Mark[] {
  const on = (at: string | null) => (at && at >= days[0]! ? days.find((d) => d >= at) : undefined);
  const marks: Mark[] = [];
  for (const i of ideas) {
    const opened = on(i.opened_on), closed = on(i.closed_on);
    if (opened && isNumber(i.average_entry)) marks.push({ x: opened, y: i.average_entry, label: `${i.short ? "sold" : "bought"} ${figure(Number(i.bought))}`, yours: true });
    // The list of the journal does not hold the price of the sale, so only its day is marked.
    if (closed) marks.push({ x: closed, label: i.close_reason ? `closed: ${i.close_reason}` : "closed", yours: true });
  }
  const levels = new Set<string>();
  for (const i of running(ideas)) {
    for (const [name, y] of [["stop", i.stop], ["target", i.target], ["planned entry", i.opened_on ? null : i.planned_entry]] as const) {
      if (!isNumber(y) || levels.has(`${name} ${y}`)) continue;
      levels.add(`${name} ${y}`);
      marks.push({ y, label: `your ${name}`, yours: true });
    }
  }
  return marks;
}

export const AboutChart = () => (
  <>
    <p><b>On the chart</b></p>
    <p><span className="yours">Your trades</span>, your stop and your target. They come from your journal.</p>
    <p>An open body closed higher, a full one lower.</p>
    <p><b>Keys</b></p>
    <p>Arrow keys read day by day, Page Up and Down by twenty. Plus and minus zoom, 0 shows all.</p>
  </>
);

// ---------- What the person has to do with it ----------

function useHolding(place: Place): Row | undefined {
  const { run } = useAsked(place.portfolio ? { capability: "portfolio.health", given: { portfolio: place.portfolio } } : null);
  const answer = run && answerOf(run);
  return answer && answer.market === marketOf(place) ? rowsOf(answer, "Holdings").find((r) => r.Symbol === place.key) : undefined;
}

const HOLDING = ["Quantity", "Price", "Value", "Share", "Gain on paper"];
const HOW: Record<string, string> = { Share: "of the portfolio", "Gain on paper": "before charges and tax" };

/** One row of a table of holdings as facts. */
const facts = (answer: Answer, title: string, row: Row, names: string[]): Fact[] => {
  const table = tableOf(answer, title)!;
  return names.filter((n) => n in row).map((n) => ({ label: n, value: row[n] ?? null, unit: table.units[table.columns.indexOf(n)] ?? "", how: HOW[n] ?? "" }));
};

export function Holding({ answer, place }: Drawn) {
  const row = useHolding(place);
  if (!row) return <p className="quiet">{place.key} is not in {place.portfolio === "*" ? "any of your portfolios" : place.portfolio}.</p>;
  return <Facts facts={facts(answer, "Holdings", row, HOLDING)} known={answer.status} market={answer.market} />;
}

const MOVED = ["3 months", "6 months", "12 months", "Ahead of the index, 6 months", "Above its 200-day average", "State"];

export function Strength({ answer, place }: Drawn) {
  const row = answer.market === marketOf(place) ? rowsOf(answer, "Momentum").find((r) => r.Symbol === place.key) : undefined;
  if (!row) return <p className="quiet">This is only measured for what you hold.</p>;
  return <Facts facts={facts(answer, "Momentum", row, MOVED)} known={answer.status} market={answer.market} />;
}

const TRADES = ["Type", "Status", "Held", "Entry", "Stop", "Target", "Result", "Idea"];

/** The journal lists every market, row for row with `data.ideas`, which says the market of each. */
export function Trades({ answer, place }: Drawn) {
  const whole = tableOf(answer, "Ideas and trades"), ideas = ideasOf(answer), market = marketOf(place);
  const table = whole && inMoney({ ...whole, rows: whole.rows.filter((_, n) => ideas[n]?.market === market) }, ["Entry", "Stop", "Target", "Result"], market);
  if (!table?.rows.length) return <NoIdea />;
  return <Glance table={table} title="Your ideas and trades" only={TRADES} known={answer.status} market={answer.market} />;
}

const NoIdea = () => <p className="quiet">You have written nothing about this share yet. An idea with a stop stands on the chart and is watched every day.</p>;

/** What the person wrote: the statement, the reasons, and what would prove it wrong. */
export function Why({ answer, place }: Drawn) {
  const ideas = ideasOf(answer).filter((i) => i.market === marketOf(place)), shown = running(ideas).length ? running(ideas) : ideas.slice(0, 1);
  if (!shown.length) return <NoIdea />;
  return (
    <>
      {shown.map((i) => (
        <article key={i.id} className={styles.idea}>
          <div className="written"><p>{i.statement}</p></div>
          <p className="by"><span className="yours">You</span>{OVER.includes(i.status) && `, ${i.status}${i.closed_on ? ` on ${day(i.closed_on)}` : ""}`}{i.next_review && `, look again on ${day(i.next_review)}`}</p>
          {(i.about.reasons.length > 0 || i.about.wrong_if.length > 0) && (
            <div className="two tight">
              <Points title="Reasons" lines={i.about.reasons} /><Points title="You were wrong if" lines={i.about.wrong_if} />
            </div>
          )}
          <div className="row">
            {!OVER.includes(i.status) && <Link className="button second" to={`/app/c/journal.change_plan?idea=${i.id}`} viewTransition>Change stop or target</Link>}
            <Link className="button bare" to={`/app/c/journal.idea?idea=${i.id}`} viewTransition>Whole history</Link>
          </div>
        </article>
      ))}
    </>
  );
}

const Points = ({ title, lines }: { title: string; lines: string[] }) => lines.length > 0 && <div><h3>{title}</h3><ul className="plain">{lines.map((l) => <li key={l}>{l}</li>)}</ul></div>;

// ---------- Test a rule ----------

const RULES = {
  trend: {
    name: "Above its average", says: "Buys when the close goes over the average of 200 days and sells when it falls under it.",
    params: "slow: 200", enter: "close > sma(close, slow)", exit: "close < sma(close, slow)",
  },
  breakout: {
    name: "New high", says: "Buys when the close goes over the highest close of the 50 days before and sells under the lowest of the 20 days before.",
    params: "up_days: 50\n  down_days: 20", enter: "close > highest(lag(close, 1), up_days)", exit: "close < lowest(lag(close, 1), down_days)",
  },
  pullback: {
    name: "Dip in a rise", says: "Buys when the share is over its average of 200 days but its RSI of 14 days is under 35, and sells when the RSI goes over 60.",
    params: "slow: 200\n  days: 14", enter: "close > sma(close, slow) and rsi(close, days) < 35", exit: "rsi(close, days) > 60",
  },
} as const;
export type RuleName = keyof typeof RULES;

/** A whole strategy file. The person sees it and can change every line of it. */
export function strategyFile(rule: RuleName, symbols: string[], market = "IN"): string {
  const { name, params, enter, exit } = RULES[rule];
  const one = symbols.length === 1;
  const id = `${rule}-${symbols.length ? symbols.join("-").toLowerCase().replace(/[^a-z0-9]+/g, "-") : market === "US" ? "sp500" : "nifty50"}`.slice(0, 40).replace(/-+$/, "");
  return `id: ${id}
title: ${name}${symbols.length ? `, ${symbols.join(", ")}` : ""}
market: ${market}
universe:
  ${symbols.length ? `symbols: [${symbols.map((s) => JSON.stringify(s)).join(", ")}]` : `index: ${market === "US" ? "SP500" : "NIFTY50"}`}
params:
  ${params}
enter: ${enter}
exit:
  when: ${exit}
size:
  weight_percent: ${one ? 95 : 10}
limits:
  positions: ${one ? 1 : 10}
  most_in_one_percent: ${one ? 100 : 10}
rebalance: day
costs:
  broker: {flat: ${market === "US" ? 0 : 20}}
  slippage_bps: 5
`;
}

const TEST = "backtest.run";
const YEARS_TESTED = 8;

/** Three plain rules to begin with. The service shows and tests whatever stands in the boxes. */
export function TestRule({ place }: { place: Place }) {
  const [rule, setRule] = useState<RuleName | null>(null);
  const symbols = place.key ? [place.key] : [];
  const services = useQuery({ queryKey: ["services"], queryFn: api.services, staleTime: Infinity });
  const there = services.data?.some((s) => s.capabilities.some((c) => c.id === TEST));
  return (
    <section id="test" aria-label="Test a rule" className={styles.panel}>
      <h2>{place.key ? "Test a rule on this share" : "Test a rule"}</h2>
      {services.data && !there ? <p className="quiet">This is not built into this Finbuzz yet. <span className="small">Its service will be {TEST}.</span></p> : (
        <>
          <p className="quiet">Choose what comes nearest. You can change every line before it runs.</p>
          <ul className="lines">
            {(Object.keys(RULES) as RuleName[]).map((r) => (
              <li key={r}>
                <button type="button" className={`line ${styles.pick}`} aria-pressed={rule === r} onClick={() => setRule(r)}>
                  <Icon name={rule === r ? "check" : "right"} /><span><strong>{RULES[r].name}</strong><br /><span className="quiet">{RULES[r].says}</span></span>
                </button>
              </li>
            ))}
          </ul>
          {rule && <RuleForm key={rule} rule={rule} symbols={symbols} market={marketOf(place)} />}
        </>
      )}
    </section>
  );
}

function RuleForm({ rule, symbols, market }: { rule: RuleName; symbols: string[]; market: string }) {
  const go = useNavigate();
  const { data, error, refetch } = useQuery({ queryKey: ["form", TEST], queryFn: () => api.form(TEST) });
  if (error) return <Failed error={error} again={() => void refetch()} />;
  if (!data) return <Loading what="Reading the boxes" />;
  if (data.off) return <p className="quiet"><Icon name="stop" className={styles.sign} /> {data.off}</p>;
  const now = today();
  const initial = { strategy: strategyFile(rule, symbols, market), start: `${Number(now.slice(0, 4)) - YEARS_TESTED}-01-01`, end: now, cash: "1000000" };
  return (
    <GivenForm
      capability={data} initial={initial}
      onSubmit={async (sent, more) => {
        const { id } = await api.submit(TEST, sent, more);
        void go(`/app/c/${TEST}?result=${id}`, { viewTransition: true });
      }}
    />
  );
}

export const AboutTest = () => (
  <>
    <p><b>What a test says</b></p>
    <p>What the rule would have done, after charges. The last fifth of the days is held back, so that you cannot fit the rule to it.</p>
    <p>One share gives few trades. A good result on it can be luck.</p>
  </>
);
