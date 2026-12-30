import { describe, expect, it } from "vitest";
import { endOf, scaleOf, sidesOf } from "./scale";

const sum = (at: number) => ({ at, shown: `₹${at}` });
const days = (...closes: number[]) => closes.map((close, i) => ({ close, shown: "", day: String(i) }));

describe("the scale of one share", () => {
  it("is one for the price and for what the business supports, from nothing upward", () => {
    const part = scaleOf({ price: sum(100), value: { low: sum(50), high: sum(200) }, days: days(90, 100) });
    expect(part(0)).toBe(0);
    expect([part(200) / part(100), part(100) / part(50)]).toEqual([2, 2]);
  });

  it("gives the price the whole height when nothing stands under it", () => {
    const part = scaleOf({ price: sum(100), value: null, days: days(90, 100) });
    expect(part(90)).toBeGreaterThan(0.1);
    expect(part(90)).toBeLessThan(0.5);
  });

  const part = (v: number) => v / 100;
  it("puts each figure on the side of its line where the price does not run", () => {
    expect(sidesOf(days(90, 91, 92), { low: sum(20), high: sum(60) }, part)).toEqual({ high: "over", low: "over" });
    expect(sidesOf(days(64, 65, 66), { low: sum(20), high: sum(60) }, part)).toEqual({ high: "under", low: "over" });
    expect(sidesOf(days(28, 27, 26), { low: sum(20), high: sum(60) }, part)).toEqual({ high: "over", low: "under" });
  });

  it("names the last price where the line does not run", () => {
    expect(endOf(days(80, 60, 60), part)).toBe("over");
    expect(endOf(days(...Array(20).fill(70), 72, 71, 70, 60), part)).toBe("under");
    expect(endOf(days(...Array(20).fill(12), 14, 13, 5), part)).toBe("over");
  });

  it("keeps the two apart when the band is thin", () => {
    expect(sidesOf(days(80, 80), { low: sum(40), high: sum(46) }, part)).toEqual({ high: "over", low: "under" });
  });
});
