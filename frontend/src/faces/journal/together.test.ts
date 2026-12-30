import { describe, expect, it } from "vitest";
import type { Answer } from "../../api/types";
import coach from "../samples/journal__risk.trade_coach.json";
import results from "../samples/journal__journal.results.json";
import { readAll, readHabits } from "./together";

const of = (run: unknown) => (run as { result: { payload: Answer } }).result.payload;

describe("all trades together", () => {
  it("has a wire for each type, with a bead for each trade", () => {
    const all = readAll(of(results))!;
    expect([all.figure, all.verdict, all.warning]).toEqual(["+₹15,762", "3 of 5 finished trades made money.", "Only 5 trades: too few to say anything about your skill."]);
    expect(all.wires).toEqual([{ name: "breakout", won: 1, lost: 1, result: "+₹9,015", way: 1 }, { name: "pullback", won: 2, lost: 1, result: "+₹6,747", way: 1 }]);
  });
  it("says why the types and the sum differ when a trade was sold in two periods", () => {
    const april = {
      market: "IN", notes: [], facts: [], headline: "",
      data: { total: { trades: 1, wins: 1, result: 80 }, result_of_all: -20, result_of_earlier_sales: 100, result_proven_wrong: 0, result_of_part_sales: 0 },
      tables: [{ title: "By type of trade", columns: ["Type", "Trades", "Win rate", "Result", "Average"], units: [], told: false, rows: [["breakout", 1, 100, 80, 80]] }],
    } as unknown as Answer;
    const all = readAll(april)!;
    expect([all.figure, all.wires[0]!.result]).toEqual(["\u2212\u20b920", "+\u20b980"]);
    expect(all.warning).toBe("Each type counts its finished trades whole: +\u20b980 in all. The result above has only the sales of this time, not the +\u20b9100 from before it.");
  });
  it("is nothing of another answer", () => expect(readAll(of(coach))).toBeNull());
});

describe("habits", () => {
  const habits = readHabits(of(coach))!;
  it("sets the worst group against the best, the dearest habit first", () => {
    expect(habits.saws.map((s) => [s.habit, s.pans[0].average, s.pans[1].average])).toEqual([
      ["Soon after a loss", "\u2212₹720", "+₹206"], ["Buying more while it falls", "\u2212₹420", "+₹169"], ["How long you hold", "\u2212₹89", "+₹257"],
    ]);
    expect([habits.figure, habits.under, habits.verdict]).toEqual(["\u2212₹720", "on average: within a day of a loss", "Soon after a loss: this habit costs you most."]);
  });
  it("says so when nothing can be compared", () => {
    const one = structuredClone(of(coach));
    for (const t of one.tables) t.rows = t.rows.slice(0, 1);
    expect(readHabits(one)).toMatchObject({ saws: [], verdict: "These trades show no habit yet." });
  });
});
