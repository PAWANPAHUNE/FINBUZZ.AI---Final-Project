import { describe, expect, it } from "vitest";
import type { Answer } from "../../api/types";
import filter from "../samples/find__screens.filter.json";
import vcp from "../samples/find__screens.vcp.json";
import { fatesOf, readSieve, unjudged, verdict } from "./read";

const of = (s: { result: { payload: unknown } }) => s.result.payload as Answer;

describe("the sieve", () => {
  const view = readSieve(of(filter));

  it("shows every rule of the person with what it removed, in the answer's order", () => {
    expect(view.yours).toBe(true);
    expect(view.layers.map((l) => [l.rule, l.n, l.shown])).toEqual([
      ["Price on profit below 25x", 29, "29"],
      ["Return on equity above 15%", 10, "10"],
    ]);
    expect([view.looked, view.lookedN, view.fit]).toEqual(["50", 50, "10"]);
  });

  it("names those that stay with their figures", () => {
    expect(view.stay.length).toBe(10);
    expect(view.stay[0]).toEqual({
      symbol: "TMPV", close: "₹249.75",
      figures: [{ label: "Price on profit", shown: "1.12 x" }, { label: "Return on equity", shown: "73.52%" }],
    });
  });

  it("sets aside what could not be judged, and does not count it as removed", () => {
    expect(view.aside).toEqual([{ symbol: "NESTLEIND", why: "price on profit: no shares; return on equity: no net profit" }]);
  });

  it("says how many were left at each step of a pattern screen, not how many were removed", () => {
    const steps = readSieve(of(vcp));
    expect(steps.yours).toBe(false);
    expect(steps.layers.map((l) => l.n)).toEqual([1, 1, 0, 0]);
    expect([steps.fit, steps.stay.length]).toEqual(["0", 0]);
  });

  it("is empty without a result, not zero", () => {
    const none = readSieve({} as Answer);
    expect([none.layers.length, none.fit, none.lookedN]).toEqual([0, "not known", null]);
  });

  it("says in one short sentence what it means", () => {
    const all = { ...view, judgedN: view.lookedN! };
    expect(verdict(all)).toBe("shares pass. Most others fail on their price on profit.");
    expect(verdict({ ...all, fitN: 0 })).toBe("shares pass. Loosen a rule and sift again.");
    const even = { ...of(filter), tables: of(filter).tables.map((t) => (t.title.startsWith("First rule") ? { ...t, rows: t.rows.map((r) => [r[0]!, 20]) } : t)) };
    expect(verdict({ ...readSieve(even), judgedN: 50 })).toBe("shares pass.");
    expect(verdict({ ...all, fitN: 1, hardest: null })).toBe("share passes.");
    expect(verdict(readSieve(of(vcp)))).toBe("shares show the pattern.");
  });

  it("says most only of more than half of those that fail, else which rule stops the most", () => {
    const table = (rows: (string | number)[][]) => ({ ...of(filter), tables: of(filter).tables.map((t) => (t.title.startsWith("First rule") ? { ...t, rows } : t)) }) as Answer;
    const three = readSieve(table([["Price on profit below 25x", 8], ["Return on equity above 15%", 6], ["Above the average of 50 days above 0%", 6]]));
    expect(verdict({ ...three, judgedN: 30, lookedN: 30 })).toBe("shares pass. Price on profit stops the most.");
    const gap = readSieve(table([["Above the average of 50 days above 0%", 20], ["Price on profit below 25x", 2]]));
    expect(verdict({ ...gap, judgedN: 32, lookedN: 32 })).toBe("shares pass. Most others fail on their gap to the 50-day average.");
  });

  it("blames no rule when nothing could be judged, and says how many were not", () => {
    expect(verdict({ ...view, fitN: 0, judgedN: 0 })).toBe("shares pass. The accounts to judge them by are missing.");
    // Fitting, stopped and not judged are the whole list: the counts on the page add up.
    expect(unjudged({ ...view, judgedN: 38 })).toBe("12 of 50 could not be judged");
    expect(unjudged({ ...view, judgedN: 50 })).toBe("");
    // Stranger, 30 December: "Most others fail" while 14 of 20 were never judged.
    expect(verdict({ ...view, fitN: 1, lookedN: 20, looked: "20", judgedN: 6 })).toBe("share passes. 14 of 20 could not be judged.");
    expect(verdict({ ...view, fitN: 0, lookedN: 20, looked: "20", judgedN: 6 })).toBe("shares pass. 14 of 20 could not be judged.");
  });

  it("lets exactly those that fit fall past the last rule", () => {
    const { fates, per } = fatesOf(view);
    expect([per, fates.length, fates.filter((f) => f === 0).length, fates.filter((f) => f === 1).length, fates.filter((f) => f === -1).length]).toEqual([1, 49, 29, 10, 10]);
  });

  it("draws one drop for several shares of a long list", () => {
    const { fates, per } = fatesOf({ ...view, fitN: 100, layers: [{ rule: "a", n: 400, shown: "400" }] });
    expect([per, fates.length]).toEqual([4, 125]);
  });

  it("keeps the rules as the server read them", () => {
    expect(view.rules).toEqual(["Price on profit below 25x", "Return on equity above 15%"]);
  });
});
