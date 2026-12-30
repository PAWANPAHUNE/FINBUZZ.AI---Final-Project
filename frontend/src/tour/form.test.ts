import { PerspectiveCamera, Vector3 } from "three";
import { expect, test } from "vitest";
import { DEEP, fit, lens, stand, TALL, UNDER, WIDE } from "../land/view";
import { landOf } from "./field";
import { ABOVE, formOf, GROWS_OVER, grownAt, roomOf, SIDE } from "./form";

const LAND = landOf([[0, 4, 9, 8], [1, -3, 2, 12], [-2, -11, -6, -7]]);

test("a height of the scene is its figure on one scale, and the land is no taller than a third of its width", () => {
  const { scale, middle, floor, points } = formOf(LAND);
  expect((LAND.high - LAND.low) * scale).toBeCloseTo(TALL);
  expect((LAND.low - floor) * scale).toBeCloseTo(UNDER);
  // The highest figure, +12% of the second one in the newest week, is one of the points.
  const top = points.reduce((a, b) => (b[1] > a[1] ? b : a));
  expect(top[1] / scale + middle).toBeCloseTo(12);
  expect([top[0], top[2]]).toEqual([0, DEEP / 2]);
});

test("each week grows to exactly its figure, and none before the front has come to it", () => {
  const last = LAND.weeks - 1;
  expect(grownAt(0, 0)).toBe(0);
  expect(grownAt(1, 2)).toBe(0);
  expect(grownAt(last + GROWS_OVER, last)).toBe(1);
  expect(grownAt(2, 0)).toBeGreaterThan(grownAt(2, 1));
});

for (const seen of [SIDE, ABOVE, { turn: 77, tilt: 20 }]) for (const size of [{ width: 930, height: 460 }, { width: 340, height: 230 }]) {
  test(`the whole land is in sight at ${size.width} from ${seen.turn}, ${seen.tilt}, also where it flies over a page`, () => {
    const { points } = formOf(LAND), room = roomOf(size), camera = new PerspectiveCamera(18, 1, 1, 160);
    const at = { x: 240, y: 200, width: 1440, height: 900 };
    const seenAt = (within?: typeof at) => {
      lens(camera, size, room, within);
      stand(camera, seen, fit(points, seen, size, room));
      const whole = within ?? size;
      return points.map((p) => { const q = new Vector3(...p).project(camera); return { x: ((q.x + 1) / 2) * whole.width, y: ((1 - q.y) / 2) * whole.height }; });
    };
    const own = seenAt(), flown = seenAt(at);
    own.forEach((p, n) => {
      expect(p.x).toBeGreaterThan(-1); expect(p.x).toBeLessThan(size.width + 1);
      expect(p.y).toBeGreaterThan(-1); expect(p.y).toBeLessThan(size.height + 1);
      // The land that flew lies exactly where the land of the page will be drawn.
      expect(flown[n]!.x).toBeCloseTo(p.x + at.x, 3);
      expect(flown[n]!.y).toBeCloseTo(p.y + at.y, 3);
    });
  });
}
test("the land is as wide and deep as the scene says", () => expect([WIDE, DEEP]).toEqual([12, 8.4]));
