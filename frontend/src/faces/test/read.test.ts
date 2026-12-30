import { describe, expect, it } from "vitest";
import type { Answer } from "../../api/types";
import run from "../samples/test__backtest.run.json";
import { readTest, verdict } from "./read";

const view = readTest(run.result.payload as unknown as Answer);

describe("the test of a rule", () => {
  it("sets the rule beside holding the index, in the server's figures", () => {
    expect([view.mine, view.index]).toEqual(["10.51%", "11.35%"]);
    expect([view.opening?.shown, view.end, view.change]).toEqual(["₹10,00,000", "₹16,14,458.15", "61.45%"]);
    expect([view.from, view.to]).toEqual(["2 Jan 2018", "18 Oct 2022"]);
    expect(view.days.length).toBe(1181);
    expect(view.days.at(-1)).toMatchObject({ mineShown: "₹16,14,458", indexShown: "₹16,74,642" });
  });

  it("finds the worst fall on the line by its three days", () => {
    const fall = view.fall!;
    expect([fall.depth, fall.indexDepth, fall.length]).toEqual(["\u221226.82%", "\u221238.44%", "579 days"]);
    expect([view.days[fall.begin]?.day, view.days[fall.deep]?.day, view.days[fall.over]?.day])
      .toEqual(["28 Aug 2018", "3 Apr 2020", "8 Jan 2021"]);
  });

  it("keeps the cost, the warning and the rules in sight", () => {
    expect(view.charges).toBe("₹32,104.26");
    expect(view.warning).toBe("1 share could not be tested: HDFC. The members of Nifty 50 and their prices do not fit together on all days. A test without the companies that failed looks too good.");
    expect(view.rules.length).toBe(10);
    expect(view.rules[0]).toContain("Nifty 50");
    expect([view.luck, view.tries]).toEqual([null, "4"]);
  });

  it("draws no line it was not given", () => {
    const none = readTest({} as Answer);
    expect([none.days.length, none.fall, none.mine, none.opening]).toEqual([0, null, "not known", null]);
  });

  it("says whether the rule beat doing nothing", () => {
    expect(verdict(view)).toBe("Your rules did worse than simply holding the index.");
    expect(view.doubt).toBe("Do not rely on it yet: 1 share could not be tested: HDFC.");
    expect(verdict(readTest({} as Answer))).toBe("No test came back.");
  });

  it("takes the chance of luck only from the same rules", () => {
    const facts = [{ label: "Chance of luck", value: 12, unit: "%", how: "" }];
    const of = (version_id: unknown) => ({ facts, data: { version_id } }) as unknown as Answer;
    const answer = run.result.payload as unknown as Answer;
    expect(readTest(answer, { "backtest.robust": of("another") }).luck).toBeNull();
    expect(readTest(answer, { "backtest.robust": of(answer.data.version_id) }).luck).toBe("12%");
  });
});
