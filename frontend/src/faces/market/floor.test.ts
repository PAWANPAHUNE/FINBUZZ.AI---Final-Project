import { describe, expect, it } from "vitest";
import { floorOf, LIFT } from "./floor";

describe("the floor of lamps", () => {
  it("has a place for each share, inside the room, whatever its shape", () => {
    for (const [w, h] of [[1240, 300], [1240, 190], [358, 300]] as const) {
      const all = floorOf(50, w, h);
      expect(all.length).toBe(50);
      expect(Math.min(...all.map((l) => l.x - l.r))).toBeGreaterThanOrEqual(0);
      expect(Math.max(...all.map((l) => l.x + l.r))).toBeLessThanOrEqual(w);
      expect(Math.min(...all.map((l) => l.y - l.r * (LIFT + 1)))).toBeGreaterThanOrEqual(-1);
      expect(Math.max(...all.map((l) => l.y + l.r))).toBeLessThanOrEqual(h);
    }
  });

  it("makes few rows in a wide room and many in a narrow one", () => {
    const rows = (w: number, h: number) => Math.max(...floorOf(50, w, h).map((l) => l.row)) + 1;
    expect(rows(1240, 190)).toBeLessThan(rows(358, 300));
  });

  it("is empty without lamps", () => {
    expect(floorOf(0, 1240, 300)).toEqual([]);
  });
});
