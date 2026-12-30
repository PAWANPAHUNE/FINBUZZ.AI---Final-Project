import { readFileSync, readdirSync } from "node:fs";
import { describe, expect, test } from "vitest";
import type { Chart } from "../api/types";
import { labelOf, read } from "./read";
import { back, frame, onAxis, periods, steps } from "./scale";

const FOLDER = "src/charts/samples";
export const sample = (name: string) => (JSON.parse(readFileSync(`${FOLDER}/${name}.json`, "utf8")) as { chart: Chart }).chart;
const chart = (more: Partial<Chart>): Chart => ({ title: "T", kind: "line", x: [], series: {}, unit: "", marks: [], ...more });

describe("the figures behind a chart", () => {
  test.each(readdirSync(FOLDER).map((f) => f.slice(0, -5)))("%s: the table holds exactly the given figures", (name) => {
    const given = sample(name);
    const { table, drawn } = read(given);
    expect(drawn).not.toBe("none");
    expect(table.columns.slice(1)).toEqual(Object.keys(given.series));
    expect(table.rows.map((r) => r[0])).toEqual(given.x);
    Object.values(given.series).forEach((values, k) => expect(table.rows.map((r) => r[k + 1])).toEqual(values));
  });

  test("a volume has not the unit of the price", () => {
    const { table, say } = read(sample("price-history"));
    expect(table.units).toEqual(["", "INR", "INR", "INR", "INR", ""]);
    expect(say(0)).toMatch(/^\d+ \w{3} 2016: open ₹[\d.]+, high ₹[\d.]+, low ₹[\d.]+, close ₹[\d.]+, volume [\d,]+$/);
  });
});

describe("how it is drawn", () => {
  test.each([
    ["price-history", "time"], ["equity", "time"], ["drawdown", "time"], ["volatility", "time"], ["returns-heat", "heat"], ["owned-pie", "pie"], ["sectors-pie", "bars"],
    ["risk-scatter", "plot"], ["protect", "plot"], ["retire", "plot"], ["needed", "plot"], ["ladder", "bars"], ["fall-bar", "bars"],
  ])("%s as %s", (name, drawn) => expect(read(sample(name)).drawn).toBe(drawn));

  test("a pie that cannot be read says why it is bars", () => {
    expect(read(sample("sectors-pie")).notes).toEqual(["A pie of 8 parts cannot be read, so it is drawn as bars."]);
    expect(read(chart({ kind: "pie", x: ["a", "b"], series: { v: [3, -1] } })).drawn).toBe("bars");
    expect(read(chart({ kind: "pie", x: ["a", "b"], series: { v: [3, null] } })).drawn).toBe("bars");
  });

  test("what cannot be drawn says so, and keeps its table", () => {
    expect(read(chart({}))).toMatchObject({ drawn: "none", notes: ["There are no figures to draw."] });
    expect(read(chart({ x: ["a"], series: { v: ["NaN"] } })).drawn).toBe("none");
    const uneven = read(chart({ x: ["a", "b"], series: { v: [1] } }));
    expect(uneven.notes[0]).toContain("same length");
    expect(uneven.table.rows).toEqual([["a", 1], ["b", null]]);
    expect(read(chart({ kind: "candles", x: ["2026-01-01"], series: { close: [1] } })).notes[0]).toContain("open, high, low and close");
  });

  test("a figure that is not known stays open and is never zero", () => {
    const got = read(sample("volatility"));
    expect(got.rows[0]!.values[0]).toBeNull();
    expect(got.say(0)).toContain("Options not known");
    expect(read(chart({ x: [1, 2, 3], series: { v: ["", null, 2] } })).rows[0]!.values).toEqual([null, null, 2]);
  });

  test("newest first is drawn from left to right, and the table keeps its order", () => {
    const got = read(chart({ x: ["2026-01-03", "2026-01-02", "2026-01-01"], series: { v: [3, 2, 1] }, marks: [{ x: "2026-01-03", y: 3, label: "end" }] }));
    expect(got.x[0]).toBe("2026-01-01");
    expect(got.rows[0]!.values).toEqual([1, 2, 3]);
    expect(got.say(2)).toBe("3 Jan 2026: v 3");
    expect(got.marks[0]!.n).toBe(2);
    expect(got.table.rows[0]).toEqual(["2026-01-03", 3]);
  });

  test("days that jump about are not a line over time", () => {
    expect(read(chart({ x: ["2026-01-03", "2026-01-01", "2026-01-02"], series: { v: [3, 1, 2] } })).drawn).toBe("plot");
  });

  test("more than eight rows: eight are drawn, all are in the table", () => {
    const series = Object.fromEntries(Array.from({ length: 10 }, (_, n) => [`s${n}`, [n, n]]));
    const got = read(chart({ x: ["2026-01-01", "2026-01-02"], series }));
    expect([got.rows.length, got.table.columns.length]).toEqual([8, 11]);
    expect(got.notes[0]).toContain("first 8 of 10");
  });

  test("a mark is the person's own only when the chart says so", () => {
    const got = read(chart({ x: ["2026-01-01", "2026-01-02"], unit: "INR", series: { v: [1, 2] }, marks: [
      { y: 5, label: "resistance" }, { x: "2026-01-02", y: 2, label: "bought 10", yours: true }, { x: "2026-01-02", label: "results" }, { x: "2026-02-01", y: 1, label: "late" }, { label: "nothing" },
    ] }));
    expect(got.marks.map((m) => [m.label, m.n, m.y, m.yours])).toEqual([["resistance", null, 5, false], ["bought 10", 1, 2, true], ["results", 1, null, false]]);
    expect(got.notes).toEqual(["“late” of 1 Feb 2026 is not on this chart: it has no figure for that."]);
    expect(got.marks.map((m) => labelOf(m, "INR"))).toEqual(["resistance ₹5", "bought 10", "results"]);
  });
});

describe("what a fresh reader proved wrong", () => {
  test("a point stands at its figure, also when a decimal comes as text or one is missing", () => {
    expect(read(chart({ kind: "scatter", x: ["14.61", "16.16", "50"], series: { v: [1, 2, 3] } })).along).toEqual([14.61, 16.16, 50]);
    const got = read(chart({ kind: "scatter", x: [14.6, null, 50], series: { v: [1, 2, 3] } }));
    expect(got.rows[0]!.values).toEqual([1, null, 3]);
    expect(got.notes[0]).toContain("1 point has no place");
    expect(got.table.rows[1]).toEqual([null, 2]);
  });
  test("candles in no order are drawn in the order of their days", () => {
    const got = read(chart({ kind: "candles", x: ["2026-01-03", "2026-01-01", "2026-01-02"], series: { open: [3, 1, 2], high: [3, 1, 2], low: [3, 1, 2], close: [3, 1, 2] } }));
    expect([got.x, got.candles!.close]).toEqual([["2026-01-01", "2026-01-02", "2026-01-03"], [1, 2, 3]]);
    expect(got.table.rows[0]![0]).toBe("2026-01-03");
  });
  test("a moment stands under its day in India, on the axis as in the words", () => {
    const got = read(chart({ x: ["2026-12-24T18:00:00Z", "2026-12-24T20:00:00Z"], series: { v: [1, 2] } }));
    expect(got.say(1)).toContain("25 Dec 2026");
    expect(frame(got.clock, 0, 1, 200).map((p) => p.label)).toEqual(["24 Dec", "25 Dec"]);
  });
});

describe("the axes", () => {
  test("round steps cover the range", () => {
    expect(steps(0, 100)).toEqual([0, 25, 50, 75, 100]);
    expect(steps(-261852, 1200)).toEqual([-300000, -200000, -100000, 0, 100000]);
    expect(steps(0, 0)).toEqual([0, 0.25, 0.5, 0.75, 1]);
    expect(steps(0, 0.1)).toEqual([0, 0.05, 0.1]);
    expect(steps(0, 0.001)).toEqual([0, 0.01]);
    expect(steps(5, 5).length).toBeGreaterThan(1);
  });
  test("figures as everywhere, without idle zeros", () => {
    expect([onAxis(200000, "INR"), onAxis(-2.5, "%"), onAxis(0.5, "INR"), onAxis(2000, ""), onAxis(1.25, "x")]).toEqual(["₹2,00,000", "−2.5%", "₹0.5", "2,000", "1.25 x"]);
  });
  test("time is cut by months, by years when long, by days when short", () => {
    const x = read(sample("price-history")).x;
    expect(frame(x, 2380, 2499, 6).map((p) => p.label).slice(0, 3)).toEqual([expect.stringMatching(/^\w{3} 2026$/), expect.stringMatching(/^\w{3}$/), expect.stringMatching(/^\w{3}$/)]);
    expect(frame(x, 0, 2499, 0.35).map((p) => p.label)).toEqual(["2016", "2017", "2018", "2019", "2020", "2021", "2022", "2023", "2024", "2025", "2026"]);
    expect(frame(x, 2490, 2499, 60)).toHaveLength(10);
    const parts = frame(x, 100, 700, 3);
    expect(parts[0]!.from).toBe(100);
    expect(parts.at(-1)!.to).toBe(700);
    parts.slice(1).forEach((p, n) => expect(p.from).toBe(parts[n]!.to + 1));
    expect(frame(["09:15", "09:20", "10:00"], 0, 2, 40).map((p) => p.label)).toEqual(["09:15", "10:00"]);
  });
  test("a period is cut by the calendar", () => {
    expect([back("2026-05-31", 3), back("2026-01-15", 1), back("2024-03-31", 1), back("2026-12-24", 12)]).toEqual(["2026-02-28", "2025-12-15", "2024-02-29", "2025-12-24"]);
    const x = read(sample("price-history")).x;
    const year = periods(x).find((p) => p.label === "1 year")!;
    expect(String(x[year.from]) >= back(String(x.at(-1)), 12)).toBe(true);
    expect(String(x[year.from - 1]) < back(String(x.at(-1)), 12)).toBe(true);
    expect(periods(["2026-01-01", "2026-01-02"])).toEqual([]);
  });
});
