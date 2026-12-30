import type { Answer, Table, Value } from "../../api/types";
import { change, day, figure, money, NOT_KNOWN } from "../../lib/figures";

const factOf = (answer: Answer | undefined, label: string) => answer?.facts?.find((f) => f.label === label);
const shownFact = (answer: Answer | undefined, label: string) => {
  const found = factOf(answer, label);
  return figure(found?.value, found?.unit);
};
const accountOf = (a: Answer | undefined) => (typeof a?.data?.account === "string" ? a.data.account : null);
const rows = (table: Table | undefined) =>
  table?.rows.map((r) => Object.fromEntries(table.columns.map((c, i) => [c, r[i] ?? null])) as Record<string, Value>) ?? [];
const tableOf = (answer: Answer | undefined, title: string) => answer?.tables?.find((t) => t.title === title);

interface Replay { evening?: string; begins?: string; has_ended?: boolean; is_hidden?: boolean }

export function readPractice(answer: Answer, more: Record<string, Answer> = {}) {
  const every = [answer, ...Object.values(more)];
  // One film is one account: the answer's own, or else the replay that was reviewed or played.
  const account = accountOf(answer)
    ?? accountOf(more["practice.review"]) ?? accountOf(more["practice.next_day"]) ?? accountOf(more["practice.open"]);
  const mine = every.filter((a) => a && account && accountOf(a) === account);
  const review = mine.find((a) => a.charts?.some((c) => c.title === "Value on each evening"));
  const worked = mine.find((a) => factOf(a, "Money"));
  const named = mine.map((a) => a.data?.name).find((n) => typeof n === "string") as string | undefined;
  // The latest evening any answer of this account knows of: an older one would work no day.
  const replay = mine
    .map((a) => a.data?.replay as Replay | undefined)
    .filter((r): r is Replay => !!r)
    .sort((a, b) => String(b.evening).localeCompare(String(a.evening)))[0];

  const chart = review?.charts.find((c) => c.title === "Value on each evening");
  const series = (name: string, i: number) => {
    const v = chart?.series[name]?.[i];
    return typeof v === "number" ? v : null;
  };
  const dates = (chart?.x ?? []).map(String);
  const frames = dates.map((iso, i) => ({
    iso,
    day: day(iso),
    mine: series("Your account", i), mineShown: money(series("Your account", i)),
    index: series("The index", i), indexShown: money(series("The index", i)),
    kept: series("What you bought first, kept", i),
  }));
  // A day played after the last review: the film goes on with what the next day said.
  const eveningOf = (a: Answer) => (a.data?.replay as Replay | undefined)?.evening ?? "";
  const played = mine.filter((a) => factOf(a, "Money and shares") && eveningOf(a)).sort((a, b) => eveningOf(b).localeCompare(eveningOf(a)))[0];
  const evening = (played?.data?.replay as Replay | undefined)?.evening;
  if (evening && dates.length && evening > dates.at(-1)!) {
    const value = factOf(played, "Money and shares")?.value;
    dates.push(evening);
    frames.push({
      iso: evening, day: day(evening),
      mine: value === null || value === undefined ? null : Number(value), mineShown: money(value),
      index: null, indexShown: NOT_KNOWN, kept: null,
    });
  }

  const trades = rows(tableOf(review, "Each trade and why"));
  const held = (frame: number) => {
    const on = dates[frame] ?? "";
    return trades
      .filter((t) => String(t.Bought) <= on && (t.Sold === "still held" || String(t.Sold) > on))
      .map((t) => {
        const isNow = frame === dates.length - 1;
        return {
          symbol: String(t.Share),
          shares: figure(t.Shares),
          price: money(t.Price),
          bought: day(String(t.Bought)),
          why: t["Why bought"] ? String(t["Why bought"]) : null,
          now: isNow ? money(t["Price sold or now"]) : null,
          gain: isNow ? change(t.Result, "INR") : null,
          gainPercent: isNow ? change(t["In percent"], "%") : null,
          up: Number(t.Result) >= 0,
        };
      });
  };

  const refused = rows(tableOf(review, "Orders that were refused"))
    .map((r) => ({ iso: String(r.From), kind: "refused" as const, text: `${r.Order}: ${r.Why}` }));
  const wentOn = rows(tableOf(review, "You went on after another look"))
    .map((r) => ({ iso: String(r.Day), kind: "went on" as const, text: `${r.Share}, ${String(r.Check).toLowerCase()}: ${r.Reason}` }));
  const bought = trades.map((t) => ({ iso: String(t.Bought), kind: "bought" as const, text: `${figure(t.Shares)} ${t.Share} at ${money(t.Price)}` }));
  const all = [...bought, ...refused, ...wentOn];
  const events = (frame: number) => all.filter((e) => e.iso === dates[frame]);

  const look = every.find((a) => tableOf(a, "Its shares"));
  const lookDay = look?.data?.day;
  // A market belongs to this account only if it is of the same replay, or neither is a replay.
  const seen = look?.data?.replay as Replay | undefined;
  const sameWorld = !account || seen?.begins === replay?.begins;
  const shares = rows(tableOf(look, "Its shares"));
  const mover = (r: Record<string, Value>) => ({ share: String(r.Share), move: change(r["That day"], "%") });
  const market = look && sameWorld && (!dates.length || lookDay === dates.at(-1))
    ? {
        day: day(typeof lookDay === "string" ? lookDay : undefined),
        index: shownFact(look, "Index"), move: change(factOf(look, "Index that day")?.value, "%"),
        rose: shownFact(look, "Shares that rose"), fell: shownFact(look, "Shares that fell"),
        roseN: Number(factOf(look, "Shares that rose")?.value ?? 0), fellN: Number(factOf(look, "Shares that fell")?.value ?? 0),
        best: shares.slice(0, 3).map(mover), worst: shares.slice(-3).reverse().map(mover),
      }
    : null;

  // What the account says of itself: the orders that wait for the next day.
  const itself = mine.find((a) => a.data && "open_orders" in a.data);
  const own = itself?.data?.kind === "own";

  const worth = [worked, mine.find((a) => factOf(a, "Money and shares")), mine.find((a) => factOf(a, "Virtual money"))];
  const total = worth[1] ? shownFact(worth[1], "Money and shares") : shownFact(worth[2], "Virtual money");
  return {
    name: named ?? null,
    frames,
    /** What the account is worth now, when there is no film yet. */
    money: total === NOT_KNOWN ? shownFact(worth[2], "Virtual money") : total,
    cash: worked ? shownFact(worked, "Money") : null,
    result: review ? shownFact(review, "Result") : null,
    percent: review ? shownFact(review, "Result in percent") : null,
    charges: review ? shownFact(review, "Charges") : null,
    same: frames.length > 0 && frames.every((f) => f.mine === f.kept),
    held,
    events,
    market,
    // Without a name the server takes the only replay there is.
    next: nextOf(replay ?? (account ? undefined : seen), named),
    replay: !!(replay ?? (account ? undefined : seen)),
    hidden: !!(replay ?? (account ? undefined : seen))?.is_hidden,
    /** An account of the days that come: its next day is there when the market has closed. */
    own,
    /** "Buy 100 SBIN at ₹780 or less": given, and not filled yet. */
    waits: rows(tableOf(itself, "Orders that wait")).map((r) => capital(String(r.Order))),
    /** The market alone, when no account is in any answer. */
    alone: !account && market
      ? (look?.charts?.[0]?.series["The index"] ?? []).filter((v): v is number => typeof v === "number")
      : null,
  };
}

function nextOf(replay: Replay | undefined, name: string | undefined) {
  if (!replay?.evening || replay.has_ended) return null;
  return { ...(name ? { account: name } : {}), days: 1, after: replay.evening };
}

const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

/** The evenings as frames of a film: one each, and several in one where there is no room for all. */
export function framesOf(days: number, room: number): { from: number; to: number }[] {
  const many = Math.max(1, Math.min(days, room));
  return days ? Array.from({ length: many }, (_, i) => ({ from: Math.round((i * days) / many), to: Math.round(((i + 1) * days) / many) - 1 })) : [];
}

export type Film = ReturnType<typeof readPractice>;

/** What the evening means, in one short sentence. It compares, it shows no figure. */
export function verdict(view: Film, at: number): string {
  const frame = view.frames[at];
  if (!frame && view.alone && view.market) {
    const { move, roseN, fellN } = view.market;
    const went = move.startsWith("+") ? "rose" : move.startsWith("\u2212") ? "fell" : "stood still";
    return `The index ${went} that day; ${roseN >= fellN ? "most shares rose" : "most shares fell"}.`;
  }
  if (!frame || view.frames.length === 1) return "No day played yet. Your practice money is waiting.";
  const when = at === view.frames.length - 1 ? "You are" : "That evening you were";
  if (frame.mine === null || frame.index === null) return "Your practice money, evening by evening.";
  if (frame.mine === frame.index) return `${when} level with the market.`;
  return `${when} ${frame.mine > frame.index ? "ahead of" : "behind"} the market.`;
}
