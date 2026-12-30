import type { Answer, Value } from "../../api/types";
import { change, day, direction, money, number, rough } from "../../lib/figures";

/** `at` is a place in the picture, `shown` the figure of the answer. */
export interface Price { at: number; shown: string }
export interface Deal extends Price { day: string; quantity: string; reason: string }
export interface Trade {
  id: string; share: string; kind: string; short: boolean; state: "idea" | "held" | "over";
  idea: string; writtenOn: string; writtenLate: boolean;
  target: Price | null; buy: Price | null; stop: Price | null; risk: string;
  entry: Deal | null; exit: Deal | null; held: string;
  worst: Price | null; best: Price | null; path: (Price & { day: string })[]; pastStop: boolean;
  result: { shown: string; round: string; way: -1 | 0 | 1; times: string } | null;
  lesson: string; again: string;
}

type Saved = Record<string, unknown>;
interface Event { kind?: string; day?: string; price?: Value; quantity?: Value; details?: { reason?: string }; replaced_by?: Value }
const ENDED = ["closed", "invalidated"], HELD = ["active", "partly_closed"];

const text = (value: unknown) => (value === null || value === undefined ? "" : String(value));
const num = (value: unknown): number | null => (text(value) === "" || !Number.isFinite(Number(value)) ? null : Number(value));

export function readJournal(answer: Answer, more: Record<string, Answer> = {}) {
  const all = [answer, ...["journal.look_back", "journal.idea", "journal.new_idea"].map((id) => more[id])].filter((a) => a !== undefined);
  const stories = new Map<string, Trade>();
  for (const a of all) {
    const saved = (a.data?.idea ?? (a.data?.planned_entry !== undefined ? a.data : null)) as Saved | null;
    if (saved && !stories.has(text(saved.id))) stories.set(text(saved.id), readTrade(a, saved, [a, more["charts.look"]]));
  }
  return { stories: [...stories.values()], sum: readSum([answer, more["journal.results"]].find((a) => a?.data?.total)) };
}

function readTrade(a: Answer, saved: Saved, charts: (Answer | undefined)[]): Trade {
  const unit = saved.market === "US" ? "USD" : "INR";
  const price = (value: unknown): Price | null => (num(value) === null ? null : { at: num(value)!, shown: money(value as Value, unit) });
  const deal = (e: Event | undefined, at: unknown): Deal | null => {
    const paid = price(at);
    return e && paid ? { ...paid, day: day(e.day), quantity: number(e.quantity, "shares"), reason: text(e.details?.reason) } : null;
  };
  const history = ((a.data?.history ?? []) as Event[]).filter((e) => !e.replaced_by);
  const opened = history.find((e) => e.kind === "opened"), closed = history.findLast((e) => e.kind === "closed");
  const status = text(saved.status), short = saved.short === true;
  const state = ENDED.includes(status) ? "over" : HELD.includes(status) ? "held" : "idea";
  const entry = deal(opened, saved.average_entry ?? opened?.price), exit = state === "over" ? deal(closed, closed?.price) : null;
  const stop = price(saved.stop);
  // The answer gives the worst and best price as a percent from the entry. The place follows from it.
  const from = (percent: unknown): Price | null =>
    entry && num(percent) !== null ? { at: entry.at * (1 + ((short ? -1 : 1) * num(percent)!) / 100), shown: change(percent as Value, "%") } : null;
  const result = state === "over" && num(saved.realised) !== null ? saved.realised as Value : null;
  const times = num(a.data?.times_risk);
  return {
    id: text(saved.id), share: text(saved.symbol), kind: text(saved.kind), short, state,
    idea: text(saved.statement), writtenOn: day(text(saved.made_on)),
    writtenLate: Boolean(saved.opened_on && text(saved.made_on) > text(saved.opened_on)),
    target: price(saved.target), buy: price(saved.planned_entry), stop, risk: price(saved.risk_at_open)?.shown ?? "",
    entry, exit, held: num(a.data?.days_held) === null ? "" : number(a.data.days_held as Value, "days"),
    worst: from(saved.mae_percent), best: from(saved.mfe_percent),
    path: readPath(charts, text(saved.symbol), text(saved.opened_on), text(saved.closed_on), unit),
    pastStop: Boolean(exit && stop && (short ? exit.at > stop.at : exit.at < stop.at)),
    result: result === null ? null : { shown: change(result, unit), round: rough(result, unit, change), way: direction(result), times: times === null ? "" : number(Math.abs(times)) },
    lesson: text(saved.lessons), again: saved.next_review ? day(text(saved.next_review)) : "",
  };
}

/** The closing prices of the days it was held, only from a chart of this very share. */
function readPath(charts: (Answer | undefined)[], share: string, since: string, until: string, unit: "INR" | "USD") {
  for (const a of charts) {
    const symbol = (a?.data?.idea as Saved | undefined)?.symbol ?? a?.data?.symbol;
    const chart = symbol === share && since ? a?.charts?.find((c) => c.series.close) : undefined;
    if (chart)
      return chart.x.map((x, i) => ({ x: text(x), value: chart.series.close![i] }))
        .filter((p) => p.x >= since && (!until || p.x <= until) && num(p.value) !== null)
        .map((p) => ({ day: day(p.x), at: num(p.value)!, shown: money(p.value, unit) }));
  }
  return [];
}

function readSum(a: Answer | undefined) {
  const total = a?.data?.total as Saved | undefined;
  if (!a || !total) return null;
  const unit = a.market === "US" ? "USD" : "INR";
  const size = (value: unknown) => (num(value) === null ? "" : money(Math.abs(num(value)!), unit));
  return {
    trades: num(total.trades) ?? 0, wins: num(total.wins) ?? 0, losses: num(total.losses) ?? 0,
    result: change(a.data.result_of_all as Value, unit), way: direction(a.data.result_of_all as Value),
    win: size(total.average_win), loss: size(total.average_loss),
    few: a.notes?.find((n) => n.startsWith("Only ")) ?? "",
  };
}

export type JournalView = ReturnType<typeof readJournal>;

/** What became of the plan, in one short sentence without a figure. */
export function verdict(t: Trade): string {
  if (t.state === "idea") return t.stop || t.target ? "A plan is ready. Nothing is bought yet." : "An idea without a plan. Nothing is bought yet.";
  if (t.state === "held") return t.stop ? "You still hold it, and the plan has a stop." : "You still hold it, and it has no stop.";
  if (!t.result) return "This trade is over, but its result is not known.";
  if (t.result.way > 0) return "This trade made money.";
  if (t.result.way === 0) return "This trade gave neither gain nor loss.";
  const times = Number(t.result.times);
  if (!t.result.times) return "You lost money on this trade.";
  if (times > 1) return t.pastStop ? "The stop did not hold: you lost more than you had planned." : "You lost more than you had planned.";
  return times < 1 ? "You lost, but less than you had planned to risk." : "You lost what you had planned to risk.";
}
