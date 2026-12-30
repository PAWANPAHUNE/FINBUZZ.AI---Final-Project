import { describe, expect, it } from "vitest";
import type { Answer, Table } from "../api/types";
import { marketDrops, marketMove, readDay, unsure, verdict } from "./day";
import { placeDrops } from "./place";

const table = (title: string, columns: string[], rows: unknown[][], units: string[] = columns.map(() => "")) => ({ title, columns, rows, units }) as unknown as Table;
const answer = (tables: Table[], rest: Partial<Answer> = {}) => ({ status: "ok", market: "IN", facts: [], notes: [], sources: [], tables, data: {}, ...rest }) as unknown as Answer;
const limit = (what: string, label: string, known: string, most: string | null, status = "broken") => ({ label, status, known, worst: known, why: "", limit: { what, name: "", least: null, most } });

const daily = (move: number, value = 100_000, last = "2026-12-24") => answer([
  table("Your portfolios today", ["Portfolio", "Value", "Change since the close before", "Last close"], [["Mine", value, move, last]], ["", "INR", "INR", ""]),
  table("Largest moves", ["Portfolio", "Symbol", "Move"], [["Mine", "INFY", -2], ["Mine", "ITC", 1], ["Other", "LT", 9]], ["", "", "%"]),
]);
const health = (own = false) => answer([
  table("Holdings", ["Symbol", "Value", "Share", "Price", "Price of"], [["ITC", 30_000, 30, 300, "2026-12-24"], ["INFY", 60_000, 60, 1_000, "2026-12-24"], ["LT", 10_000, 10, 4_000, "2026-12-24"]], ["", "INR", "%", "INR", ""]),
], { data: { own_limits: own, limits: [limit("one_holding", "every single holding: at most 15%", "60", "15"), limit("number_of_holdings", "number of holdings: at least 15", "3", null)] } } as Partial<Answer>);
const board = (change: number) => answer([], { data: { rows: { NIFTY50: { change, day: "2026-12-24" } } } } as Partial<Answer>);
const ideas = answer([table("Ideas and holdings", ["Symbol", "State", "Price", "Stop", "Target", "Look again on"], [
  ["ITC", "a review is due", 300, 250, 400, "2026-12-20"], ["INFY", "the stop is passed", 1_000, 1_400, 2_000, "2027-01-20"],
])]);

describe("the sentence", () => {
  it.each([
    [-1, -1.05, "The market fell, and your money fell with it."],
    [-1, -1.4, "The market fell, and your money fell more."],
    [-1, -0.5, "The market fell, but your money fell less."],
    [1, -0.5, "The market rose, but your money fell."],
    [0.02, 0.05, "The market hardly moved. Your money did too."],
    [0.02, 1, "The market hardly moved. Your money rose."],
    [null, -1, "Your money fell."],
    [1, null, "The Indian market rose."],
    [null, null, "The day is not worked out yet."],
  ])("market %s, mine %s", (market, mine, says) => {
    expect(verdict(market, mine)).toBe(says);
    expect(says.split(" ").length).toBeLessThanOrEqual(14);
  });
});

describe("the day of a portfolio", () => {
  const day = readDay({ daily: daily(-1_500), health: health(), board: board(-0.96), ideas }, "Mine", { INFY: "Infosys" }, "2026-12-26");
  it("says what the day did and shows the answer's own figure", () => {
    expect(day.says).toBe("The market fell, and your money fell more.");
    expect(day.figure).toMatchObject({ text: "\u2212\u20b91,500", way: -1, when: "Thursday, 24 December" });
    expect(day.mood).toBeLessThan(0);
  });
  it("hangs the largest part first, and never invents a move", () => {
    expect(day.drops.map((d) => [d.symbol, d.name, d.move])).toEqual([["INFY", "Infosys", -2], ["ITC", "ITC", 1], ["LT", "LT", null]]);
  });
  it("puts a passed stop first, names no share twice and gives at most three", () => {
    expect(day.looks.map((l) => l.what)).toEqual(["Infosys fell below your stop", "Your idea on ITC is due", "Your money is in 3 shares"]);
    expect(day.looks[0]!.why).toContain("your stop is");
  });
  it("calls a usual mark usual, and a limit yours", () => {
    const why = (own: boolean) => readDay({ health: health(own) }, "Mine").looks[0]!.why;
    expect(why(false)).toContain("usual is at most 15%");
    expect(why(true)).toContain("your limit is 15%");
  });
  it("warns of old prices only", () => {
    expect(day.warning).toBe("");
    expect(readDay({ daily: daily(-1_500) }, "Mine", {}, "2027-01-05").warning).toContain("newest prices");
  });
  it("says what it could not check", () => expect(unsure({ health: health(), ideas })).toEqual(["weak shares", "dates ahead"]));
});

describe("the market alone", () => {
  const all = answer([table("How the markets ended", ["Market", "Value", "Move", "In"], [["Gold", 4_000, 1.2, "%"], ["Nifty 50", 25_000, -0.96, "%"], ["VIX", 14, 3, "%"]])], { data: { rows: { NIFTY50: { change: -0.96 } } } } as Partial<Answer>);
  it("reads the index and the best known markets", () => {
    expect(marketMove(all)?.move).toBe(-0.96);
    expect(marketMove(null)).toBeNull();
    expect(marketDrops(all).map((d) => d.name)).toEqual(["Nifty 50", "Gold"]);
  });
});

describe("the picture", () => {
  const drop = (symbol: string, part: number, move: number | null) => ({ symbol, name: symbol, part, partText: "", worthText: "", move, moveText: "" });
  it("hangs what fell and stands what rose, as far as it moved", () => {
    const { drops: [a, b, c] } = placeDrops([drop("a", 20, -1), drop("b", 20, -2), drop("c", 20, 1)], 1_200);
    expect(a!.y).toBeGreaterThan(a!.bar);
    expect(b!.y - b!.r - b!.bar).toBeGreaterThan(a!.y - a!.r - a!.bar);
    expect(c!.y).toBeLessThan(c!.bar);
  });
  it("gives twice the money twice the area", () => {
    const { drops: [a, b] } = placeDrops([drop("a", 40, -1), drop("b", 20, -1)], 1_200);
    expect((a!.r / b!.r) ** 2).toBeCloseTo(2, 5);
  });
  it("fits above the foot of the screen, and still hangs what fell more deeper", () => {
    const all = [30, 20, 10].map((p, n) => drop(`s${n}`, p, -1 - n)), whole = placeDrops(all, 1_200), low = placeDrops(all, 1_200, true, 230);
    expect(whole.height).toBeGreaterThan(300);
    expect(low.height).toBeLessThanOrEqual(230);
    expect(low.drops[2]!.y - low.drops[2]!.r).toBeGreaterThan(low.drops[0]!.y - low.drops[0]!.r);
    expect(placeDrops(all, 358, true, 100)).toEqual(placeDrops(all, 358));
  });
  it("fits a low screen on a day when some rose and some fell", () => {
    const day = [0.98, -0.26, 0.24, 0.9, 0.87, 0, 0.13, 0.33].map((m, n) => drop(`s${n}`, 16 - n, m));
    expect(placeDrops(day, 1_208, true, 305).height).toBeLessThanOrEqual(305);
  });
  it("keeps the line about the bar out of every drop", () => {
    const at = (moves: number[]) => placeDrops(moves.map((m, n) => drop(`s${n}`, 1, m)), 358);
    expect(at([-1, -1, -1, 1]).says.y).toBeLessThan(at([-1, -1, -1, 1]).bars[0]!.y);
    expect(at([1, 1, 1, -1]).says.y).toBeGreaterThan(at([1, 1, 1, -1]).bars[0]!.y);
    const both = at([-1, 1, 1, -1]);
    expect(both.says.y).toBeGreaterThan(Math.max(...both.drops.map((d) => d.y + d.r)));
    expect(both.says.y).toBeLessThan(both.height);
    // Wide, with drops on both sides: two lines across from the first drop, and no room of their own.
    const wide = placeDrops([1, -1, 1, 1].map((m, n) => drop(`s${n}`, 1, m)), 1_200), bar = wide.bars[0]!.y;
    expect(wide.says).toEqual({ y: bar + 12, wide: 120 });
    expect(wide.pitch * 0.88).toBeGreaterThan(wide.says.wide);
    expect(wide.drops[0]!.y).toBeLessThan(bar);
  });
  it.each([358, 700, 1_240])("stays inside %s px", (width) => {
    const { drops, height } = placeDrops([9, 8, 7, 6, 5, 4, 3, 2].map((p, n) => drop(`s${n}`, p, n % 2 ? 3 : -4)), width);
    for (const d of drops) {
      expect(d.x - d.r).toBeGreaterThanOrEqual(0);
      expect(d.x + d.r).toBeLessThanOrEqual(width);
      expect(d.y - d.r).toBeGreaterThanOrEqual(0);
      expect(d.y + d.r).toBeLessThanOrEqual(height);
    }
  });
});
