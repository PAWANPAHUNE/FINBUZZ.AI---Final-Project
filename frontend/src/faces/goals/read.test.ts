import { describe, expect, it } from "vitest";
import type { Answer } from "../../api/types";
import plan from "../samples/goals__goals.plan.json";
import retire from "../samples/goals__goals.retire.json";
import sip from "../samples/goals__sums.sip.json";
import returns from "../samples/goals__funds.returns.json";
import overlap from "../samples/goals__funds.overlap.json";
import { readGoals } from "./read";

const answer = (s: { result: { payload: unknown; status: string; reason_code?: string } }) =>
  ({ ...(s.result.payload as object), status: s.result.status, reason_code: s.result.reason_code }) as Answer;

describe("the way to a goal", () => {
  it("says the chance with the sum the person pays, not with the sum that would be needed", () => {
    const v = readGoals(answer(plan));
    if (v.kind !== "plan") throw new Error(v.kind);
    expect(v.chance).toEqual({ text: "7 of 100", lit: 7 });
    expect(v.canPay).toEqual({ value: 25000, text: "₹25,000" });
    expect(v.neededText).toBe("₹34,675");
    expect(v.goals.map((g) => [g.name, g.years, g.costText, g.reachedText])).toEqual([
      ["House deposit", 6, "₹35,46,298", "37 of 100"],
      ["Education", 14, "₹66,83,454", "17 of 100"],
    ]);
    // All goals together are never likelier than the least likely one.
    expect(v.chance!.lit).toBeLessThanOrEqual(Math.min(...v.goals.map((g) => g.reached!.lit)));
  });

  it("draws the futures of the first goal with what it gets of that money", () => {
    const v = readGoals(answer(plan));
    if (v.kind !== "plan") throw new Error(v.kind);
    expect(v.ends).toMatchObject({ low: 2592472, mid: 3333130, high: 4343945, lowText: "₹25,92,472" });
    expect(v.endsPay).toBe("₹25,000");
  });

  it("shows a plan for a single goal, and one without a sum of the person", () => {
    const one = answer(plan);
    const cut = (title: string) => one.tables.find((t) => t.title === title)!;
    const single = { ...one, facts: one.facts.filter((f) => !f.label.startsWith("All goals met")), tables: one.tables.map((t) => (t.title === "Your goals" || t.title.startsWith("Your money") ? { ...t, rows: t.rows.slice(0, 1) } : t)) };
    expect(readGoals(single as Answer)).toMatchObject({ kind: "plan", verdict: "House deposit needs more than ₹25,000 a month." });
    const mine = ["You can put in", "Reached with what you put in"];
    const open = { ...one, facts: one.facts.filter((f) => !mine.includes(f.label)), tables: one.tables.filter((t) => t !== cut("Your money, in the order of your goals") && t !== cut("The first goal, with what it gets of your money")) };
    const v = readGoals(open as Answer);
    expect(v).toMatchObject({ kind: "plan", chance: null, canPay: null, neededText: "₹34,675", endsPay: "₹32,850", verdict: "Pay this, and each goal is likely to be met." });
  });

  it("calls all goals together less sure only when they are", () => {
    const one = answer(plan);
    const paid = (together: number, each: number[]) => ({
      ...one,
      facts: one.facts.map((f) => (f.label === "Reached with what you put in" ? { ...f, value: together } : f)),
      tables: one.tables.map((t) => (t.title !== "Your money, in the order of your goals" ? t : {
        ...t,
        rows: t.rows.map((r, n) => r.map((c, i) => (t.columns[i] === "Reached in" ? each[n]! : t.columns[i] === "Is that enough?" ? "enough" : c))),
      })),
    }) as Answer;
    expect(readGoals(paid(80, [96, 80]))).toMatchObject({ verdict: "What you pay is enough for every goal." });
    expect(readGoals(paid(95, [96, 99]))).toMatchObject({ verdict: "What you pay is enough for every goal." });
    expect(readGoals(paid(72, [85, 80]))).toMatchObject({ verdict: "Each goal is covered; reaching all of them together is less sure." });
  });

  it("has the yearly spread of a retirement, point by point", () => {
    const v = readGoals(answer(retire));
    if (v.kind !== "retire") throw new Error(v.kind);
    expect(v.chance).toEqual({ text: "44 of 100", lit: 44 });
    expect(v.points).toHaveLength(56);
    expect(v.points[0]).toMatchObject({ age: 35, lowText: "₹20,83,759", midText: "₹23,74,018", highText: "₹27,08,814" });
  });

  it("says what to pay each month until work stops, when nothing was entered", () => {
    const one = answer(retire);
    const open = { ...one, charts: [], facts: one.facts.map((f) => (f.label === "Lasts in" ? { ...f, value: null } : f)) };
    const v = readGoals(open as Answer);
    expect(v).toMatchObject({ kind: "retire", chance: null, points: [], verdict: "Pay this until you stop, and your money is likely to last." });
    if (v.kind === "retire") expect(v.neededText).toMatch(/^₹/);
  });

  it("splits a saving sum into what was put in and what grew", () => {
    const v = readGoals(answer(sip));
    expect(v).toMatchObject({ kind: "sum", endText: "₹22,40,359", inText: "₹12,00,000", growthText: "₹10,40,359" });
  });

  it("reads the record of a fund by how long it was held", () => {
    const v = readGoals(answer(returns));
    if (v.kind !== "record") throw new Error(v.kind);
    expect(v.yearlyText).toBe("17.75%");
    expect(v.periods.map((p) => p.held)).toEqual(["one year", "3 years", "5 years", "10 years"]);
    expect(v.periods[0]).toMatchObject({ worstText: "\u221221.45%", bestText: "100.06%" });
  });

  it("reads how much two funds hold the same", () => {
    expect(readGoals(answer(overlap))).toMatchObject({ kind: "overlap", overlapText: "14.40%", first: "Fund A", second: "Fund B" });
  });

  it("says what it means in at most fourteen words", () => {
    const said = [plan, retire, sip, returns, overlap].map((sample) => {
      const view = readGoals(answer(sample));
      return view.kind === "none" ? "" : view.verdict;
    });
    expect(said).toEqual([
      "₹25,000 a month is not enough for any of these goals.",
      "Not enough yet to be sure your money lasts.",
      "This is what your saving becomes, if the return holds.",
      "The longer people held this fund, the steadier it was.",
      "The two funds hold some of the same shares.",
    ]);
    for (const words of said) expect(words.split(" ").length).toBeLessThanOrEqual(14);
  });

  it("draws nothing for an answer without figures", () => {
    expect(readGoals({ headline: "", reason_code: "" } as Answer).kind).toBe("none");
  });
});
