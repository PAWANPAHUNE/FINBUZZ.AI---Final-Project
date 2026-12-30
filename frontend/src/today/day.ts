// What the day did, read from saved answers. Every figure that is shown is the answer's own; only
// places in the picture and comparisons in words are worked out here.
import type { Answer, Value } from "../api/types";
import { change, day as dayOf, direction, money, percent } from "../lib/figures";
import { coinOf, rowsOf, tablesOf, words } from "../workspaces/cells";
import { areOwn, limitsOf } from "../workspaces/Limits";

export interface Drop {
  symbol: string;
  name: string;
  /** Percent of the money: the size of the drop. */
  part: number;
  partText: string;
  worthText: string;
  /** Percent since the close before: how far it hangs under the bar or stands over it. */
  move: number | null;
  moveText: string;
}

export interface Look {
  what: string;
  why: string;
  act: string;
  to: string;
  /** The share it is about, so that its drop answers too. */
  symbol: string;
  /** It is a rule that the person set. */
  own: boolean;
}

export interface Day {
  says: string;
  /** -1 a falling day, 1 a rising one: the light of the room. */
  mood: number;
  figure: { text: string; way: -1 | 0 | 1; when: string } | null;
  drops: Drop[];
  /** Holdings that do not fit into the picture. */
  more: number;
  looks: Look[];
  /** The one line that could change a decision. */
  warning: string;
}

export interface Answers {
  daily?: Answer | null;
  health?: Answer | null;
  ideas?: Answer | null;
  momentum?: Answer | null;
  events?: Answer | null;
  board?: Answer | null;
}

export const MOST_DROPS = 8;
export const MOST_LOOKS = 3;
/** Percent. Smaller moves are none, and a smaller distance to the market is the same as it. */
const STILL = 0.1, ALIKE = 0.15;
/** A move of this much gives the room its whole light. */
const WHOLE_MOOD = 1.5;
const LATE_DAYS = 4;

const num = (value: unknown): number | null => (value === null || value === undefined || value === "" || !Number.isFinite(Number(value)) ? null : Number(value));
const wayOf = (move: number) => (Math.abs(move) < STILL ? 0 : move > 0 ? 1 : -1);
const DID = { "-1": "fell", "0": "hardly moved", "1": "rose" } as const;
const did = (way: number) => DID[String(way) as keyof typeof DID];

/** Market and own money in one sentence. Null: not known. */
export function verdict(market: number | null, own: number | null): string {
  if (market === null && own === null) return "The day is not worked out yet.";
  if (own === null) return `The Indian market ${did(wayOf(market!))}.`;
  if (market === null) return `Your money ${did(wayOf(own))}.`;
  const theirs = wayOf(market), mine = wayOf(own);
  if (!theirs || !mine) return `The market ${did(theirs)}. Your money ${theirs === mine ? "did too" : did(mine)}.`;
  if (theirs !== mine) return `The market ${did(theirs)}, but your money ${did(mine)}.`;
  const ahead = Math.abs(own) - Math.abs(market);
  if (Math.abs(ahead) < ALIKE) return `The market ${did(theirs)}, and your money ${did(mine)} with it.`;
  return ahead > 0 ? `The market ${did(theirs)}, and your money ${did(mine)} more.` : `The market ${did(theirs)}, but your money ${did(mine)} less.`;
}

export function marketMove(board: Answer | null | undefined): { move: number; day: string } | null {
  const nifty = (board?.data?.rows as Record<string, { change?: number; day?: string }> | undefined)?.NIFTY50;
  return typeof nifty?.change === "number" ? { move: nifty.change, day: nifty.day ?? "" } : null;
}

/** Thursday, 24 December. */
export const longDay = (iso: string) =>
  new Date(`${iso.slice(0, 10)}T00:00:00Z`).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" }).replace(/^(\w+) /, "$1, ");

export function readDay(answers: Answers, portfolio: string, names: Record<string, string> = {}, today = ""): Day {
  const { daily, health, board } = answers;
  const called = (symbol: string) => names[symbol] ?? symbol;
  const mine = ownRow(daily, portfolio);
  const changed = num(mine?.row["Change since the close before"]), worth = num(mine?.row.Value);
  const own = changed !== null && worth !== null && worth !== changed ? (changed / (worth - changed)) * 100 : null;
  const market = marketMove(board);
  const last = words(mine?.row["Last close"]);

  const held = rowsOf(health, "Holdings"), coin = coinOf(health?.market);
  const moves = new Map(rowsOf(daily, "Largest moves").filter((r) => r.Portfolio === portfolio).map((r) => [words(r.Symbol), num(r.Move)]));
  const drops = held
    .filter((r) => num(r.Share) !== null && Number(r.Share) > 0)
    .sort((a, b) => Number(b.Share) - Number(a.Share))
    .map((r): Drop => {
      const symbol = words(r.Symbol), move = moves.get(symbol) ?? null, part = Number(r.Share);
      return {
        symbol, part, move, name: called(symbol), partText: percent(r.Share), worthText: money(r.Value, coin),
        moveText: move === null ? "" : change(move, "%"),
      };
    });

  return {
    says: verdict(market?.move ?? null, own),
    mood: Math.max(-1, Math.min(1, (own ?? market?.move ?? 0) / WHOLE_MOOD)),
    figure: changed === null ? null : { text: change(mine!.row["Change since the close before"], mine!.coin), way: direction(changed), when: last && longDay(last) },
    drops: drops.slice(0, MOST_DROPS), more: Math.max(0, drops.length - MOST_DROPS),
    looks: readLooks(answers, called),
    warning: warningOf(health, daily, changed, last, today),
  };
}

function ownRow(daily: Answer | null | undefined, portfolio: string) {
  const title = "Your portfolios today";
  if (!daily) return undefined;
  const all = daily.tables.filter((t) => t.title === title)
    .flatMap((t, n) => tablesOf(daily, title)[n]!.map((row) => ({ row, coin: t.units[t.columns.indexOf("Value")] === "USD" ? "USD" as const : "INR" as const })));
  return all.find(({ row }) => row.Portfolio === portfolio);
}

function warningOf(health: Answer | null | undefined, daily: Answer | null | undefined, changed: number | null, last: string, today: string): string {
  const usual = num(health?.facts.find((f) => f.label === "Loss on a bad day")?.value);
  if (changed !== null && usual !== null && changed < 0 && -changed > usual) return `This is more than a usual bad day costs you (${money(health!.facts.find((f) => f.label === "Loss on a bad day")!.value, coinOf(health!.market))}).`;
  if (last && today && Date.parse(today) - Date.parse(last) > LATE_DAYS * 86_400_000) return `The newest prices are of ${dayOf(last)}.`;
  if (num(health?.facts.find((f) => f.label === "Not matched")?.value)) return "Some of what you own has no price, so it is not counted.";
  return daily && daily.status !== "ok" ? "Some prices are missing, so the change may be larger." : "";
}

const shareAt = (symbol: string, market = "IN") => `/app/research/share/${encodeURIComponent(symbol)}${market === "IN" ? "" : `?market=${market}`}`;

/** At most three, the person's own rules first, no share twice. Never advice to buy or sell. */
function readLooks({ health, ideas, momentum, events }: Answers, called: (symbol: string) => string): Look[] {
  const found: Look[] = [], own = areOwn(health), coin = coinOf(ideas?.market);
  const add = (look: Look) => { if (found.length < MOST_LOOKS && !(look.symbol && found.some((l) => l.symbol === look.symbol))) found.push(look); };
  const journal = rowsOf(ideas, "Ideas and holdings");
  const about = (symbol: string, market: string | undefined) => ({ symbol, to: shareAt(symbol, market), act: `Look at ${called(symbol)}` });
  const price = (value: Value | undefined) => money(value, coin);

  for (const r of journal) if (words(r.State).includes("the stop is passed")) add({ ...about(words(r.Symbol), ideas?.market), own: true, what: `${called(words(r.Symbol))} fell below your stop`, why: `${price(r.Price)} now, your stop is ${price(r.Stop)}` });

  const broken = limitsOf(health).filter((l) => l.status === "broken"), held = rowsOf(health, "Holdings");
  const largest = [...held].sort((a, b) => Number(b.Share) - Number(a.Share))[0];
  const usual = (most: string | null) => `${own ? "your limit is" : "usual is at most"} ${percent(most)}`;
  for (const { limit } of broken) {
    if (limit.what === "one_holding" && largest) add({ own, symbol: words(largest.Symbol), to: "/app/portfolio", act: "See what it could cost", what: `${called(words(largest.Symbol))} is a large part`, why: `${percent(largest.Share)} of your money, ${usual(limit.most)}` });
    if (limit.what === "one_sector") {
      const top = rowsOf(health, "Sectors").filter((r) => r.Sector !== "cash").sort((a, b) => Number(b.Share) - Number(a.Share))[0];
      if (top) add({ own, symbol: "", to: "/app/portfolio", act: "See what it could cost", what: `Much of it is ${words(top.Sector)}`, why: `${percent(top.Share)} of your money, ${usual(limit.most)}` });
    }
  }

  for (const r of journal) if (words(r.State).includes("the target is reached")) add({ ...about(words(r.Symbol), ideas?.market), own: true, what: `${called(words(r.Symbol))} reached your target`, why: `${price(r.Price)} now, your target is ${price(r.Target)}` });
  for (const r of rowsOf(events, "Events").slice(0, 2)) {
    const symbol = words(r.For);
    add({ ...about(symbol, events?.market), own: false, what: `${called(symbol)}: ${words(r.What) || words(r.Kind)}`, why: `On ${dayOf(words(r.Day))}` });
  }
  for (const r of journal) if (words(r.State).includes("a review is due")) add({ ...about(words(r.Symbol), ideas?.market), own: true, what: `Your idea on ${called(words(r.Symbol))} is due`, why: `You wanted to look again on ${dayOf(words(r["Look again on"]))}` });
  for (const r of rowsOf(momentum, "Momentum")) if (words(r.State).startsWith("weak")) add({ ...about(words(r.Symbol), momentum?.market), own: false, what: `${called(words(r.Symbol))} is weak`, why: "Below its long average, and behind the market" });
  const few = broken.find(({ limit }) => limit.what === "number_of_holdings");
  if (few) add({ own, symbol: "", to: "/app/portfolio/build", act: "Spread it wider", what: `Your money is in ${Number(few.known)} shares`, why: `${own ? "Your limit is" : "Usual is"} ${few.label.split(": ")[1] ?? ""}` });
  return found;
}

/** What could not be checked. "Nothing to look at" may only be said when this is empty. */
export function unsure(answers: Answers): string[] {
  const missing: string[] = [];
  if (!answers.health || limitsOf(answers.health).some((l) => l.status === "not verified")) missing.push("your limits");
  if (!answers.ideas) missing.push("your stops and targets");
  if (!answers.momentum) missing.push("weak shares");
  if (!answers.events) missing.push("dates ahead");
  return missing;
}

/** Without holdings the day of the markets hangs from the bar, in silver: it is nobody's. */
export function marketDrops(board: Answer | null | undefined): Drop[] {
  const wanted = ["Nifty 50", "Nifty Bank", "S&P 500", "Nasdaq 100", "Nikkei 225", "Hang Seng", "Gold", "Brent crude"];
  const rows = rowsOf(board, "How the markets ended");
  return wanted.flatMap((name) => {
    const r = rows.find((one) => one.Market === name), move = num(r?.Move);
    return r && move !== null ? [{ symbol: name, name, part: 1, partText: "", worthText: "", move, moveText: change(r.Move, "%") }] : [];
  });
}
