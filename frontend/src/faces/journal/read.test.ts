import { describe, expect, it } from "vitest";
import type { Answer } from "../../api/types";
import look from "../samples/journal__journal.look_back.json";
import idea from "../samples/journal__journal.new_idea.json";
import results from "../samples/journal__journal.results.json";
import { readJournal, verdict } from "./read";

const answer = (s: { result: { payload: unknown; status: string; as_of: string } }) =>
  ({ ...(s.result.payload as object), status: s.result.status, as_of: s.result.as_of }) as Answer;
const main = answer(results), back = answer(look), fresh = answer(idea);
const all = { "journal.results": main, "journal.look_back": back, "journal.new_idea": fresh };
const withIdea = (change: object): Answer => ({ ...back, data: { ...back.data, idea: { ...(back.data.idea as object), ...change } } });

describe("a finished trade as a story", () => {
  const story = readJournal(main, all).stories[0]!;

  it("has the idea and says that it was written down after the trade", () => {
    expect(story).toMatchObject({ share: "RELIANCE", kind: "breakout", idea: "New high of the quarter (example)", writtenOn: "26 Dec 2026", writtenLate: true });
  });

  it("has the plan with the person's own prices", () => {
    expect(story.target).toEqual({ at: 1480, shown: "₹1,480" });
    expect(story.buy).toEqual({ at: 1369.1, shown: "₹1,369.10" });
    expect(story.stop).toEqual({ at: 1310, shown: "₹1,310" });
    expect(story.risk).toBe("₹2,364");
  });

  it("has what happened: the purchase, the sale and how far the price went", () => {
    expect(story.entry).toMatchObject({ day: "1 Dec 2026", at: 1369.1, shown: "₹1,369.10", quantity: "40 shares" });
    expect(story.exit).toMatchObject({ day: "24 Dec 2026", at: 1228.8, shown: "₹1,228.80", reason: "stop" });
    expect(story.held).toBe("23 days");
    expect(story.worst!.shown).toBe("−10.95%");
    expect(story.worst!.at).toBeCloseTo(1219.2, 1);
    expect(story.best!.shown).toBe("+1.38%");
    expect(story.pastStop).toBe(true);
    expect(story.state).toBe("over");
  });

  it("has the result with its sign, and an empty place for the lesson", () => {
    expect(story.result).toEqual({ shown: "−₹5,861", round: "−₹5,861", way: -1, times: "2.48" });
    expect(story.lesson).toBe("");
  });

  it("does not have the prices of the days between, and does not make them up", () => {
    expect(story.path).toEqual([]);
  });

  it("follows the days when a chart of the same share is there, and no other", () => {
    const chart = (symbol: string): Answer => ({ ...back, data: { symbol }, charts: [{ title: "One candle for each day", kind: "candles", x: ["2026-11-30", "2026-12-01", "2026-12-15", "2026-12-24", "2026-12-26"], series: { close: [1, 1372, 1301.5, 1228, 2] }, unit: "INR", marks: [] }] });
    expect(readJournal(main, { ...all, "charts.look": chart("RELIANCE") }).stories[0]!.path.map((p) => p.at)).toEqual([1372, 1301.5, 1228]);
    expect(readJournal(main, { ...all, "charts.look": chart("TITAN") }).stories[0]!.path).toEqual([]);
  });

  it("turns best and worst round for a short sale", () => {
    const short = readJournal(withIdea({ short: true, stop: 1430, target: 1250, mae_percent: -4, mfe_percent: 6 })).stories[0]!;
    expect(short.worst!.at).toBeCloseTo(1423.9, 1);
    expect(short.best!.at).toBeCloseTo(1287, 0);
    expect(short.pastStop).toBe(false);
  });

  it("shows a trade that is still held without an end or a result", () => {
    const open = readJournal({ ...withIdea({ status: "active", closed_on: null, quantity: 40 }), facts: back.facts.filter((f) => f.label !== "Result"), data: { ...withIdea({ status: "active", closed_on: null, quantity: 40 }).data, history: (back.data.history as object[]).slice(0, 2) } }).stories[0]!;
    expect(open).toMatchObject({ state: "held", exit: null, result: null });
  });
});

describe("the verdict on a trade", () => {
  const { stories } = readJournal(main, all);
  const over = stories[0]!;
  it("says what the result means in at most 14 words", () => {
    expect(verdict(over)).toBe("The stop did not hold: you lost more than you had planned.");
    expect(verdict(over).split(" ").length).toBeLessThanOrEqual(14);
  });
  it("keeps to what is known", () => {
    expect(verdict({ ...over, pastStop: false, result: { shown: "−₹100", round: "−₹100", way: -1, times: "0.40" } })).toBe("You lost, but less than you had planned to risk.");
    expect(verdict({ ...over, result: { shown: "+₹100", round: "+₹100", way: 1, times: "0.40" } })).toBe("This trade made money.");
    expect(verdict({ ...over, result: null })).toBe("This trade is over, but its result is not known.");
    expect(verdict(stories[1]!)).toBe("A plan is ready. Nothing is bought yet.");
    expect(verdict({ ...over, state: "held", stop: null })).toBe("You still hold it, and it has no stop.");
  });
});

describe("an idea that was never bought", () => {
  const story = readJournal(main, all).stories[1]!;
  it("has a plan and nothing that happened", () => {
    expect(story).toMatchObject({ share: "INFY", state: "idea", entry: null, exit: null, result: null, again: "25 Jan 2027" });
    expect(story.buy).toEqual({ at: 1500, shown: "₹1,500" });
  });
});

describe("all trades together", () => {
  it("counts them and says when they are too few", () => {
    const { sum } = readJournal(main, all);
    expect(sum).toMatchObject({ trades: 5, wins: 3, losses: 2, result: "+₹15,761.50", win: "₹8,650.50", loss: "₹5,095" });
    expect(sum!.few).toBe("Only 5 trades: too few to say anything about your skill.");
  });

  it("has no story and no sum for an empty journal", () => {
    expect(readJournal({ ...main, data: {}, facts: [], tables: [], notes: [] })).toEqual({ stories: [], sum: null });
  });
});
