import { describe, expect, it } from "vitest";
import type { Answer } from "../../api/types";
import board from "../samples/day__market.board.json";
import review from "../samples/day__market.closing_review.json";
import brief from "../samples/day__market.morning_brief.json";
import events from "../samples/day__risk.events.json";
import { readDay, verdict } from "./read";

const answer = (s: { result: { payload: unknown; status: string; as_of: string } }) =>
  ({ ...(s.result.payload as object), status: s.result.status, as_of: s.result.as_of }) as Answer;
const main = answer(brief);
const all = { "market.morning_brief": main, "market.closing_review": answer(review), "market.board": answer(board), "risk.events": answer(events) };
const view = readDay(main, all);

describe("what changed", () => {
  it("takes the last session from the board, with its day", () => {
    expect(view.session).toEqual({ day: "24 Dec 2026", move: "−0.96%", way: -1, words: "fell 0.96%" });
    expect(view.closed).toBe(true);
  });

  it("falls back to the brief's own sentence when there is no board", () => {
    expect(readDay(main).session).toMatchObject({ move: "−0.96%", way: -1, day: "24 Dec 2026" });
  });

  it("counts winners and losers and names the best and the weakest sector", () => {
    expect(view.width).toEqual({ rose: "8", fell: "42" });
    expect(view.sectors).toEqual({ best: "Nifty Bank", bestMove: "−0.02%", worst: "Nifty IT", worstMove: "−2.38%" });
  });

  it("tells the night in the world only from markets with a move", () => {
    expect(view.night).toEqual([{ name: "S&P 500", words: "rose 0.71%" }, { name: "Brent crude", words: "rose 0.17%" }]);
  });

  it("says that a first briefing has nothing to compare with", () => {
    expect(view.first).toBe(true);
    expect(view.changed).toEqual([]);
  });
});

describe("what it means for what the person owns", () => {
  it("puts each story once on the line, in order of time", () => {
    expect(view.stories.length).toBe(11);
    expect(view.stories[0]).toMatchObject({ share: "INFY", when: "24 Dec 2026, 15:59" });
    expect(view.stories.at(-1)).toMatchObject({ when: "26 Dec 2026, 15:05", kind: "merger or stake", own: true });
    expect(new Set(view.stories.map((s) => s.link)).size).toBe(11);
  });

  it("gives the date until which no event is known, and that this is not proof", () => {
    expect(view.dates).toEqual({ shares: 8, until: "05 Jan 2027", ahead: [] });
  });

  it("does not claim to know what the day did to the money", () => {
    expect(view.money).toEqual([]);
  });

  it("tells it when the daily summary is there", () => {
    const daily = { ...main, tables: [{ title: "Your portfolios today", columns: ["Portfolio", "Value", "Change since the close before"], units: ["", "INR", "INR"], rows: [["Example", "353047.00", "-4021.50"]], told: false }] };
    expect(readDay(main, { ...all, "report.daily": daily }).money).toEqual([{ name: "Example", words: "lost ₹4,021.50", way: -1 }]);
  });
});

describe("the verdict", () => {
  it("joins the market and what the person owns in at most 14 words", () => {
    expect(verdict(view)).toBe("Most shares fell, and one you own is in the news.");
    expect(verdict(view).split(" ").length).toBeLessThanOrEqual(14);
  });
  it("says what happened to the money when that is known", () => {
    expect(verdict({ ...view, money: [{ name: "Example", words: "lost ₹4,021.50", way: -1 }] })).toBe("Most shares fell, and what you own lost with them.");
    expect(verdict({ ...view, money: [{ name: "Example", words: "gained ₹10", way: 1 }] })).toBe("Most shares fell, but what you own gained.");
  });
  it("does not call silence good news", () => {
    expect(verdict({ ...view, stories: [] })).toBe("Most shares fell. No news on what you own was found.");
    expect(verdict({ ...view, stories: [], width: null, session: null })).toBe("How the market ended is not known. No news on what you own was found.");
  });
});

describe("what to look at", () => {
  it("gives at most three, each with a reason", () => {
    expect(view.looks.length).toBeLessThanOrEqual(3);
    expect(view.looks.every((l) => l.why.length > 0)).toBe(true);
  });

  it("starts with the newest story of substance and ends with the ceiling of the method", () => {
    expect(view.looks[0]).toMatchObject({ what: "Infosys stock: Three US units to merge into healthcare IT arm" });
    expect(view.looks.at(-1)).toMatchObject({ what: "At most 40% in shares" });
    expect(view.looks.at(-1)!.why).toContain("only part of the scores");
  });
});

it("works with the review of the evening as the main answer", () => {
  const evening = readDay(answer(review), { "market.closing_review": answer(review) });
  expect(evening.session).toMatchObject({ move: "−0.96%", day: "24 Dec 2026" });
  expect(evening.closed).toBe(false);
  expect(evening.stories).toHaveLength(7);
});

it("says what is not known for an empty answer", () => {
  const none = readDay({ ...main, headline: "", tables: [], data: {}, as_of: null });
  expect(none.session).toBeNull();
  expect(none.stories).toEqual([]);
  expect(none.looks).toEqual([]);
});
