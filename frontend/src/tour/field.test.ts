import { expect, test } from "vitest";
import { above, contour, extreme, fineOf, hit, landOf, nearest, step, tint } from "./field";

const ROWS = [[0, 4, 9, 8], [1, -3, 2, 12], [-2, -11, -6, -7]];

test("the land is exact at every sector and week", () => {
  const land = landOf(ROWS);
  ROWS.forEach((row, i) => row.forEach((v, j) => expect(land.height(i, j)).toBe(v)));
});

test("between two figures the land never goes past them", () => {
  const land = landOf(ROWS);
  for (let i = 0; i < 2; i++) for (let j = 0; j < 3; j++) {
    const corners = [ROWS[i]![j]!, ROWS[i + 1]![j]!, ROWS[i]![j + 1]!, ROWS[i + 1]![j + 1]!];
    for (let a = 0; a <= 10; a++) for (let b = 0; b <= 10; b++) {
      const h = land.height(i + a / 10, j + b / 10);
      expect(h).toBeGreaterThanOrEqual(Math.min(...corners) - 1e-9);
      expect(h).toBeLessThanOrEqual(Math.max(...corners) + 1e-9);
    }
  }
});

test("lines stand at round heights, and the level of the Nifty 50 is one of them", () => {
  const land = landOf(ROWS);
  expect(land.step).toBe(2);
  expect(land.levels).toEqual([-10, -8, -6, -4, -2, 0, 2, 4, 6, 8, 10, 12]);
  expect(landOf([[3, 4], [5, 6]]).levels).toContain(0);
});

test("a line lies at its height all the way", () => {
  const land = landOf(ROWS), fine = fineOf(land, 40, 40);
  let seen = 0;
  for (const level of land.levels.slice(1, -1)) for (const line of contour(fine, level)) for (const [u, v] of line) {
    seen++;
    expect(Math.abs(land.height(u, v) - level)).toBeLessThan(0.05);
  }
  expect(seen).toBeGreaterThan(200);
});

test("a hill has a closed line and a slope an open one", () => {
  const hill = contour(fineOf(landOf([[0, 0, 0], [0, 9, 0], [0, 0, 0]]), 8, 8), 5);
  expect(hill).toHaveLength(1);
  expect(hill[0]![0]).toEqual(hill[0]!.at(-1));
  const slope = contour(fineOf(landOf([[0, 9], [0, 9]]), 8, 8), 5);
  expect(slope).toHaveLength(1);
  expect(slope[0]![0]).not.toEqual(slope[0]!.at(-1));
});

test("the land above a height is closed along the edge, and has the right size", () => {
  const rings = above(fineOf(landOf([[0, 10], [0, 10]]), 4, 50), 5);
  expect(rings).toHaveLength(1);
  expect(rings[0]![0]).toEqual(rings[0]!.at(-1));
  const size = Math.abs(rings[0]!.slice(1).reduce((sum, [x, y], n) => sum + rings[0]![n]![0] * y - x * rings[0]![n]![1], 0) / 2);
  expect(size).toBeCloseTo(0.5, 2);
});

test("a week without a price stays open and is passed over by the keys", () => {
  const land = landOf([[1, null, 3], [1, 2, 3]]);
  expect(land.height(0, 0.5)).toBeNaN();
  expect(land.height(0.5, 1)).toBeNaN();
  expect(land.height(1, 1)).toBe(2);
  expect(nearest(land, 0.1, 1.1)).toBeNull();
  expect(step(land, { sector: 0, week: 0 }, 0, 1)).toEqual({ sector: 0, week: 2 });
  expect(contour(fineOf(land, 4, 4), 2).flat().every(([u]) => u >= 0)).toBe(true);
});

test("the tint changes at the lines only, and tells above from below", () => {
  const land = landOf([[-20, 20], [-20, 20]]);
  expect(land.step).toBe(5);
  expect(tint(land, 0)).toBe(tint(land, 4.9));
  expect(tint(land, 5)).toBeGreaterThan(tint(land, 4.9));
  expect(tint(land, 0)).toBeGreaterThan(0);
  expect(tint(land, -0.1)).toBeLessThan(0);
  expect(tint(land, -20)).toBe(-1);
});

test("a line of sight finds the nearer hill, not what lies behind it", () => {
  const land = landOf([[0, 0, 0, 0, 0], [0, 10, 0, 10, 0], [0, 0, 0, 0, 0]]);
  const found = hit(land, { from: [1, 6, 8], to: [1, 6, -8] })!;
  expect(found.u).toBeCloseTo(1, 5);
  expect(found.v).toBeGreaterThan(3);
  expect(hit(land, { from: [1, 20, 8], to: [1, 20, -8] })).toBeNull();
});

test("the highest and the lowest of a week", () => {
  const land = landOf(ROWS);
  expect(extreme(land, 3, 1)).toEqual({ sector: 1, week: 3 });
  expect(extreme(land, 3, -1)).toEqual({ sector: 2, week: 3 });
});
