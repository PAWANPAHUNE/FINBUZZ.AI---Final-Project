import { describe, expect, it } from "vitest";
import { layout, scaleFor } from "./layout";
import type { Plan, Slot } from "./read";

const slot = (symbol: string, now: number, after: number) => ({ symbol, name: symbol, now, after }) as Slot;
const plan = { trades: [], slots: [slot("A", 16, 13), slot("B", 15, 7), slot("C", 13, 15), slot("D", 12, 12), slot("E", 12, 12), slot("F", 12, 14), slot("G", 10, 10), slot("H", 10, 10), slot("I", 0, 4), slot("cash", 0, 3)] } as unknown as Plan;

describe("the room of the picture", () => {
  it.each([240, 260, 330, 480])("both sides stay inside %i pixels", (room) => {
    const drawn = layout(plan, 100000, room);
    expect(drawn.height).toBeLessThanOrEqual(room);
    expect(drawn.height).toBeGreaterThan(room * 0.8);
  });
  it("a low room puts a name and its figures in one line", () => {
    expect(layout(plan, 100000, 240).short).toBe(true);
    expect(layout(plan, 100000, 560).short).toBe(false);
  });
  it("in the lowest room two names are still far enough apart to be hit", () => {
    const [first, second] = layout(plan, 100000, 240).right;
    expect(second!.bandTop + second!.band / 2 - (first!.bandTop + first!.band / 2)).toBeGreaterThanOrEqual(24);
  });
  it("without a room it has its own", () => expect(scaleFor(plan.slots, 0)).toEqual({ body: 390, band: 50, gap: 6 }));
});
