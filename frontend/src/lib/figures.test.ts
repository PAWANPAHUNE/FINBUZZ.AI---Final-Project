import { describe, expect, it } from "vitest";
import type { Value } from "../api/types";
import held from "./figures.cases.json";
import { change, day, direction, figure, moment, money, rough, time } from "./figures";

describe("figures", () => {
  it.each(held.cases as [Value, string, string][])("%s %s is %s, as the server says", (value, unit, said) => {
    expect(figure(value, unit)).toBe(said.replace(/^-/, "\u2212"));
  });

  it("gives a change its sign and an amount none", () => {
    expect(change(12.5, "%")).toBe("+12.50%");
    expect(change("-3", "INR")).toBe("\u2212₹3");
    expect(change(0, "%")).toBe("0%");
    expect(change(0.0001, "%")).toBe("0.00%");
    expect(change(null, "%")).toBe("not known");
    expect([direction("4.1"), direction(-1), direction(null)]).toEqual([1, -1, 0]);
  });

  it("never shows a missing figure as nothing or zero", () => {
    for (const gap of [null, undefined, "", "n/a"]) expect(money(gap)).toBe("not known");
  });

  it("keeps a day a day and tells the time of India", () => {
    expect(day("2026-12-24")).toBe("24 Dec 2026");
    expect(day("2026-12-24T20:00:00+00:00")).toBe("25 Dec 2026");
    expect(moment("2026-12-24T01:12:00Z")).toBe("24 Dec 2026, 06:42");
    expect(moment("2026-12-24T06:42:10")).toBe("24 Dec 2026, 06:42");
    expect(time("2026-12-24T18:30:00.123456+00:00")).toBe("00:00");
    expect(figure("2026-12-24 09:15 to 15:30")).toBe("2026-12-24 09:15 to 15:30");
    expect(figure("2026-12-24")).toBe("24 Dec 2026");
  });

  it("rounds a figure for one look, and never to nothing", () => {
    expect([rough("14.61", "%"), rough(-157717.7, "INR"), rough("353047.00", "INR"), rough(0.31, "%"), rough(null, "%")]).toEqual(["15%", "\u2212₹1,57,718", "₹3,53,047", "0.31%", "not known"]);
    expect([rough(6.16, "%", change), rough(-45.5, "%", change)]).toEqual(["+6%", "\u221246%"]);
  });
});
