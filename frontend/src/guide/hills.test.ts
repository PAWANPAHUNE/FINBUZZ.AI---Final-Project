import { expect, test } from "vitest";
import { DEEP, WIDE } from "../land/view";
import type { Feature } from "../tour/features";
import { landOf, routeOf, spotsOf, stagesOf, wrapped } from "./hills";

const COUNTS = [4, 5, 3, 3, 6, 4, 5, 3, 5, 4, 5, 2, 3, 1, 8, 4, 4];

test("every hill is exactly as high as its number of services", () => {
  const spots = spotsOf(COUNTS), land = landOf(spots);
  spots.forEach((p, n) => expect(land(p.x, p.z)).toBeCloseTo(COUNTS[n]!, 9));
});

test("no land is higher than the highest hill, and nowhere it falls far below the plain", () => {
  const land = landOf(spotsOf(COUNTS));
  for (let x = -WIDE / 2; x <= WIDE / 2; x += 0.2) for (let z = -DEEP / 2; z <= DEEP / 2; z += 0.2) {
    expect(land(x, z)).toBeLessThan(8.3);
    expect(land(x, z)).toBeGreaterThan(-0.4);
  }
});

test("the route goes through every place in order and stays on the land", () => {
  const spots = spotsOf(COUNTS), route = routeOf(spots);
  spots.forEach((p, n) => {
    const here = route.find((r) => r.at === n)!;
    expect([here.x, here.z]).toEqual([expect.closeTo(p.x, 9), expect.closeTo(p.z, 9)]);
  });
  expect(route.every((r) => Math.abs(r.x) <= WIDE / 2 && Math.abs(r.z) <= DEEP / 2)).toBe(true);
  expect(route.map((r) => r.at)).toEqual([...route.map((r) => r.at)].sort((a, b) => a - b));
});

test("one feature, or none, is no error", () => {
  expect(landOf(spotsOf([3]))(spotsOf([3])[0]!.x, spotsOf([3])[0]!.z)).toBeCloseTo(3);
  expect(spotsOf([])).toEqual([]);
  expect(routeOf([])).toEqual([]);
});

test("the parts of the day follow the features, and a new one joins the part before it", () => {
  const features = ["day", "news", "find", "brand-new", "portfolio", "gym"].map((key) => ({ key })) as Feature[];
  expect(stagesOf(features)).toEqual([
    { name: "In the morning", from: 0, to: 1 }, { name: "Before a trade", from: 2, to: 3 },
    { name: "What you own", from: 4, to: 4 }, { name: "Handing it over", from: 5, to: 5 },
  ]);
});

test("a long name takes two lines of about the same length", () => {
  expect(wrapped("Funds, goals and retirement")).toEqual(["Funds, goals", "and retirement"]);
  expect(wrapped("Find shares")).toEqual(["Find shares"]);
});
