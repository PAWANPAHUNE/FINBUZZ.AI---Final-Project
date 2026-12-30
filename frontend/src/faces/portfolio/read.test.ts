import { describe, expect, it } from "vitest";
import type { Answer } from "../../api/types";
import health from "../samples/portfolio__portfolio.health.json";
import crisis from "../samples/portfolio__risk.crisis_replay.json";
import hidden from "../samples/portfolio__portfolio.hidden.json";
import { partOf, readBook, verdictOf } from "./read";

const answer = (s: { result: { payload: unknown; status: string; sources: unknown; as_of: string; market: string } }) =>
  ({ ...(s.result.payload as object), status: s.result.status, sources: s.result.sources, as_of: s.result.as_of, market: s.result.market }) as Answer;
const main = answer(health), falls = answer(crisis);
const all = { "portfolio.health": main, "risk.crisis_replay": falls };
const names = { ICICIBANK: "ICICI Bank", INFY: "Infosys" };

describe("what the person owns", () => {
  it("lists each holding by weight with the answer's own figures", () => {
    const book = readBook(main, all, names);
    expect(book.totalText).toBe("₹3,53,047");
    expect(book.holdings).toHaveLength(8);
    expect(book.holdings[0]).toMatchObject({ name: "ICICI Bank", shareText: "16.16%", shareShort: "16%", valueText: "₹57,050", over: true, gainText: "+₹13,660.50" });
    expect(book.holdings.filter((h) => h.over)).toHaveLength(1);
    expect(book.holdings.find((h) => h.symbol === "LT")!.name).toBe("LT");
  });

  it("calls a usual mark a usual mark, not the person's own limit", () => {
    expect(readBook(main, all).mark).toMatchObject({ text: "15%", own: false });
  });

  it("holds every fall of the past with the loss and the change of each share that the server gave", () => {
    const { falls: found, worst } = readBook(main, all);
    expect(found.map((f) => f.year)).toEqual(["2008", "2015", "2018", "2020", "2021", "2024"]);
    expect(worst).toMatchObject({ year: "2008", lossText: "\u2212₹1,57,718", partial: false });
    expect(worst!.each.get("ICICIBANK")).toMatchObject({ text: "\u221276.41%", short: "\u221276%", standIn: false });
    expect(worst!.each.get("ICICIBANK")!.keep).toBeCloseTo(0.2359);
    // One share rose in that year. It is not drawn as a loss.
    expect(worst!.each.get("SUNPHARMA")).toMatchObject({ text: "+6.16%" });
    expect(worst!.each.get("SUNPHARMA")!.keep).toBeGreaterThan(1);
  });

  it("refuses falls that were worked out for other holdings", () => {
    const other = { ...falls, facts: falls.facts.map((f) => (f.label === "Value today" ? { ...f, value: 10 } : f)) };
    expect(readBook(main, { "risk.crisis_replay": other }).falls).toEqual([]);
    expect(readBook(main).worst).toBeNull();
  });

  it("says why where the value of it all is not known", () => {
    const facts = main.facts.map((f) => (f.label === "Value today" ? { ...f, value: null, how: "no price of ITC" } : f));
    const book = readBook({ ...main, facts });
    expect([book.totalText, book.whyNoTotal]).toEqual([null, "The value of it all is not known: no price of ITC."]);
    expect(readBook(main).whyNoTotal).toBe("");
  });

  it("has no holdings, and no made-up ones, for an answer without them", () => {
    const book = readBook(answer(hidden));
    expect(book.holdings).toEqual([]);
    expect(book.totalText).toBeNull();
  });
});

describe("what it means, in at most fourteen words", () => {
  const book = readBook(main, all, names);
  it("says how it stands, then how much a year like that would take", () => {
    expect(verdictOf(book, null)).toBe("You are up ₹26,819, but a lot rests on ICICI Bank.");
    expect(verdictOf(book, book.worst)).toBe("A fall like 2008 would take almost half of it.");
    for (const said of [verdictOf(book, null), ...book.falls.map((f) => verdictOf(book, f))]) expect(said.split(" ").length).toBeLessThanOrEqual(14);
  });
  it("puts a part into words without claiming more than it knows", () => {
    expect([0.03, 0.11, 0.18, 0.26, 0.365, 0.447, 0.51, 0.7].map(partOf)).toEqual(
      ["a small part", "about a tenth", "about a fifth", "about a quarter", "more than a third", "almost half", "about half", "more than half"]);
  });
  it("says that every limit is kept only when each one was checked", () => {
    const kept = { ...main, data: { ...main.data, limits: (main.data.limits as { status: string }[]).map((l) => ({ ...l, status: "ok" })) } } as Answer;
    expect(verdictOf(readBook(kept, {}, names), null)).toBe("You are up ₹26,819, and every usual mark is kept.");
    const unsure = { ...main, data: { ...main.data, limits: (main.data.limits as { status: string }[]).map((l) => ({ ...l, status: "not verified" })) } } as Answer;
    expect(verdictOf(readBook(unsure, {}, names), null)).toBe("You are up ₹26,819, but not every mark could be checked.");
  });
});

describe("with a limit for one share saved under Risk limits", () => {
  const without = { ...main, data: { ...main.data, limits: (main.data.limits as { limit: { what: string } }[]).filter((l) => l.limit.what !== "one_holding") } };
  const limit = (state: string, above: string[]) => readBook({ ...without, data: { ...without.data, account_limit: { state, above } } }, {}, names);

  it("says how much the person is up, and that no share is above their limit", () => {
    const book = limit("kept", []);
    expect(book.holdings.filter((h) => h.over)).toEqual([]);
    expect(verdictOf(book, null)).toMatch(/^You are up ₹[\d,]+, and no share is above your limit\.$/);
  });

  it("names the share that is above it", () => {
    expect(verdictOf(limit("broken", ["ICICIBANK"]), null)).toMatch(/^You are up ₹[\d,]+, but ICICI Bank is above your limit\.$/);
  });
});
