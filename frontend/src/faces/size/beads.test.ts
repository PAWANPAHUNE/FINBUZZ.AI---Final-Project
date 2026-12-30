import { describe, expect, it } from "vitest";
import { beadsIn, GAP } from "./beads";

describe("one drop for each share", () => {
  it.each([[24, 1000, 300], [24, 960, 190], [1, 900, 200], [300, 900, 200], [48, 640, 160]])("%i of them stay inside %i by %i", (n, width, height) => {
    const { across, side } = beadsIn(n, width, height), down = Math.ceil(n / across);
    expect(side).toBeGreaterThan(5);
    expect(across * side + (across - 1) * GAP).toBeLessThanOrEqual(width);
    expect(down * side + (down - 1) * GAP).toBeLessThanOrEqual(height);
  });
  it("has a shape of its own where the page gives no room", () => expect(beadsIn(24, 340, 0)).toEqual({ across: 10, side: 0 }));
});
