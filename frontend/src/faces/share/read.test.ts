import { describe, expect, it } from "vitest";
import type { Answer } from "../../api/types";
import look from "../samples/share__charts.look.json";
import company from "../samples/share__research.company.json";
import fair from "../samples/share__research.fair_value.json";
import { planOf, readShare, verdict } from "./read";

const of = (s: { result: { payload: unknown } }) => s.result.payload as Answer;
const more = { "charts.look": of(look), "research.fair_value": of(fair), "research.company": of(company) };
const view = readShare(of(company), more);

describe("the dossier of one share", () => {
  it("leads with the price and the day of the price, not the day of the accounts", () => {
    expect([view.symbol, view.price.shown, view.day]).toEqual(["TITAN", "₹4,776", "24 Dec 2026"]);
    expect(view.days.length).toBe(130);
    expect(view.days.at(-1)).toMatchObject({ day: "24 Dec 2026", shown: "₹4,776", close: 4776 });
  });

  it("holds the value range as the server says them", () => {
    expect([view.value?.low.shown, view.value?.high.shown]).toEqual(["₹535.29", "₹1,880.66"]);
    expect(view.growth.map((g) => [g.growth, g.low.shown, g.high.shown])).toEqual([
      ["0%", "₹535.29", "₹767.63"], ["10%", "₹756.76", "₹1,183.34"], ["20%", "₹1,121.18", "₹1,880.66"],
    ]);
  });

  it("says dollars for a share of the US", () => {
    const us = (a: Answer) => ({ ...a, market: "US" }) as Answer;
    const seen = readShare(us(of(company)), { "charts.look": us(of(look)), "research.fair_value": us(of(fair)) });
    expect([seen.price.shown, seen.value?.low.shown, seen.days.at(-1)?.shown, seen.unit]).toEqual(["$4,776.00", "$535.29", "$4,776.00", "USD"]);
  });

  it("puts what to be careful about first", () => {
    expect(view.warnings.map((w) => w.title)).toEqual(["The price asks for very fast growth", "The accounts check"]);
    expect(view.warnings[0]?.text).toContain("39.80% to 54.10%");
    expect(view.warnings[1]?.text).toContain("1 warning signs");
    expect(view.notDone).toEqual(["Promises of the management", "News and events"]);
  });

  it("works from the value answer alone and draws nothing that is missing", () => {
    const alone = readShare(of(fair), {});
    expect([alone.price.shown, alone.days.length]).toEqual(["₹4,776", 0]);
    const none = readShare({} as Answer);
    expect([none.price.shown, none.value, none.warnings.length]).toEqual(["not known", null, 0]);
  });

  it("says where the price stands against what the profit supports", () => {
    expect(verdict(view)).toBe("The price is above what its profit supports.");
    expect(view.alarm).toBe("The accounts check raises a warning.");
    expect(verdict(readShare({} as Answer))).toBe("What this share is worth cannot be worked out.");
  });

  it("keeps another share's answers out", () => {
    const other = { ...of(look), data: { ...of(look).data, symbol: "INFY" } };
    const mine = readShare(of(company), { "charts.look": other, "research.fair_value": of(fair) });
    expect([mine.symbol, mine.days.length]).toEqual(["TITAN", 130]);
    const elsewhere = { ...of(fair), facts: of(fair).facts.map((f) => (f.label === "Price" ? { ...f, value: 1 } : f)) };
    expect(readShare(of(company), { "research.fair_value": elsewhere }).value).toBeNull();
  });

  // Tata Motors on 24 Dec 2026, shortened: its value comes from cash, and its last profit holds a gain that comes once.
  const table = (title: string, columns: string[], rows: (string | number | null)[][]) => ({ title, columns, units: [], rows });
  const motors = {
    ...of(fair),
    facts: [{ label: "Price", value: 249.75, unit: "INR", how: "" }, { label: "Lowest case", value: 68.29, unit: "INR", how: "" }, { label: "Highest case", value: 174.56, unit: "INR", how: "" }],
    data: { way: "free cash" },
    tables: [
      table("Value of one share from its cash", ["Growth for five years %", "Case 1", "Case 2"], [["Return asked for %", 11, 14], [0, 174.56, 68.29]]),
      table("Value of one share from its profit", ["Growth for five years %", "Case 1", "Case 2"], [["Return asked for %", 11, 14], [0, 2682.78, 1854.35]]),
    ],
  } as unknown as Answer;
  const report = {
    ...of(company), charts: [],
    facts: [{ label: "Price", value: 249.75, unit: "INR", how: "" }],
    data: { symbol: "TMPV", trend: "down" },
    tables: [
      table("The parts of this report", ["Part", "Result"], []),
      table("Year by year", ["", "to Mar 2025", "to Mar 2026"], [["Profit before interest, tax and write-offs (EBITDA)", 55490, 24615], ["Net profit", 27830, 82390]]),
    ],
  } as unknown as Answer;

  it("takes the value of the way that the server chose", () => {
    const found = readShare(report, { "research.fair_value": motors });
    expect(found.growth.map((g) => [g.low.shown, g.high.shown])).toEqual([["₹68.29", "₹174.56"]]);
    expect(verdict(found)).toBe("The price is above what its cash supports.");
  });

  it("warns of a profit that is larger than what the business earned", () => {
    expect(readShare(report, { "research.fair_value": motors }).alarm).toBe("Last year's profit holds money from outside its business. Look before you trust it.");
    expect(view.alarm).toBe("The accounts check raises a warning.");
  });

  it("calls growth very fast only when it is, and names what has to grow", () => {
    const at = (way: string, least: number, most: number) => readShare(of(company), { "research.fair_value": { ...of(fair), data: { way }, facts: [...of(fair).facts.filter((f) => !f.label.startsWith("Growth the price")),
      { label: "Growth the price assumes, least", value: least, unit: "%", how: "" }, { label: "Growth the price assumes, most", value: most, unit: "%", how: "" }] } as Answer }).warnings.map((w) => `${w.title}: ${w.text}`).join(" / ");
    expect(at("free cash", -1.1, 6.1)).not.toContain("growth");
    expect(at("free cash", 21, 30)).toContain("The price asks for very fast growth: It assumes cash grows 21% to 30% a year");
    expect(at("earnings", 21, 30)).toContain("It assumes profit grows");
  });

  it("says of a bank that its worth cannot be read this way", () => {
    const bank = { ...report, data: { symbol: "HDFCBANK", trend: "up" }, tables: [
      table("The parts of this report", ["Part", "Result"], []),
      table("Not done and why", ["Part", "Why"], [["Fair value range", "no range could be worked out: it is a bank, insurer or other finance company"]]),
    ] } as unknown as Answer;
    expect(verdict(readShare(bank))).toBe("Rising. What a bank or lender is worth cannot be read this way.");
    expect(verdict(readShare({ ...bank, tables: bank.tables.slice(0, 1) } as Answer))).toBe("Rising. What it is worth cannot be worked out.");
  });
});

it("the size takes the price along, and a stop by twice the usual move of a day", () => {
  const look = (move: number | null) => ({ market: "IN", facts: [{ label: "Usual move of a day (ATR)", value: move, unit: "INR", how: "" }] }) as unknown as Answer;
  expect(planOf("TMPV", look(6.89), 249.75)).toEqual({ symbol: "TMPV", entry: "249.75", stop: "235.97" });
  expect(planOf("TMPV", look(null), 249.75)).toEqual({ symbol: "TMPV", entry: "249.75" });
  expect(planOf("TMPV", look(200), 249.75)).toEqual({ symbol: "TMPV", entry: "249.75" });
  expect(planOf("TMPV", null, null)).toEqual({ symbol: "TMPV" });
});
