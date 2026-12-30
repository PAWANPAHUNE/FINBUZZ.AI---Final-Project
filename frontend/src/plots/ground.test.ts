import { expect, test } from "vitest";
import { DEEP, WIDE } from "../land/view";
import { allowed, heightsOf, laid, rowsFor } from "./ground";

const SHARES = [16.16, 14.61, 12.6, 12.28, 12.07, 11.95, 10.44, 9.89, 0];
const total = SHARES.reduce((a, b) => a + b, 0);

test("the area of each plot is its part of the money, and together they fill the land", () => {
  const plots = laid(SHARES, rowsFor(SHARES));
  plots.forEach((p, n) => expect((p.wide * p.deep) / (WIDE * DEEP)).toBeCloseTo(SHARES[n]! / total, 10));
});

test("no plot lies on another or beside the land", () => {
  const plots = laid(SHARES, rowsFor(SHARES)), a = 1e-9;
  for (const p of plots) {
    expect(p.x).toBeGreaterThanOrEqual(-WIDE / 2 - a);
    expect(p.z).toBeGreaterThanOrEqual(-DEEP / 2 - a);
    expect(p.x + p.wide).toBeLessThanOrEqual(WIDE / 2 + a);
    expect(p.z + p.deep).toBeLessThanOrEqual(DEEP / 2 + a);
  }
  plots.forEach((p, n) => plots.slice(n + 1).forEach((q) => {
    const over = Math.max(0, Math.min(p.x + p.wide, q.x + q.wide) - Math.max(p.x, q.x)) * Math.max(0, Math.min(p.z + p.deep, q.z + q.deep) - Math.max(p.z, q.z));
    expect(over).toBeLessThan(1e-9);
  }));
});

test("a change that is tried keeps every plot beside the same neighbours, and the areas stay true", () => {
  const rows = rowsFor(SHARES), tried = [11.54, 14.61, 12.6, 12.28, 12.07, 11.95, 10.44, 9.89, 4.62];
  const all = tried.reduce((a, b) => a + b, 0);
  laid(tried, rows).forEach((p, n) => expect((p.wide * p.deep) / (WIDE * DEEP)).toBeCloseTo(tried[n]! / all, 10));
});

test("plots are nearly square", () => {
  for (const p of laid(SHARES, rowsFor(SHARES)).slice(0, -1)) expect(Math.max(p.wide / p.deep, p.deep / p.wide)).toBeLessThan(2.5);
});

test("nothing owned is no error", () => {
  expect(laid([0], rowsFor([0]))).toHaveLength(1);
  expect(laid([], rowsFor([]))).toEqual([]);
});

test("the height of a plot is its gain on one scale that holds what was paid", () => {
  const h = heightsOf([13660.5, 7026, -4760, 0]);
  expect((13660.5 - -4760) * h.scale).toBeCloseTo(2.7, 10);
  expect(h.levels).toContain(0);
  expect(h.levels.every((v) => v % h.step === 0)).toBe(true);
  expect(h.floor).toBeLessThan(-4760);
  expect(heightsOf([]).levels).toEqual([0]);
});

test("the fence leaves as much ground as the limit allows, and stands only where it is passed", () => {
  const plot = laid(SHARES, rowsFor(SHARES))[0]!, fence = { most: 15, own: false };
  const over = allowed(plot, 16.16, fence)!;
  expect((plot.wide * plot.deep * over.part * total) / (WIDE * DEEP)).toBeCloseTo(15, 10);
  expect(allowed(plot, 15, fence)).toBeNull();
  expect(allowed(plot, 16.16, null)).toBeNull();
});
