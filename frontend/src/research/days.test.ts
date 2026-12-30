import { expect, it } from "vitest";
import { days } from "./days";

const now = new Date("2026-12-30T04:00:00+05:30");

it("says today only of figures of today, and else names their day", () => {
  expect(days("", "2026-12-30", now)[""]).toBe("today");
  expect(days("", "2026-12-24", now)[""]).toBe("as of 24 Dec 2026");
  expect(days("", undefined, now)[""]).toBe("at the newest close");
});

it("keeps the days behind, and one that was asked for", () => {
  expect(Object.values(days("", "2026-12-24", now))).toEqual(["as of 24 Dec 2026", "a month ago", "three months ago", "six months ago", "a year ago"]);
  expect(days("2026-02-02", "2026-02-02", now)["2026-02-02"]).toBe("on 2026-02-02");
});
