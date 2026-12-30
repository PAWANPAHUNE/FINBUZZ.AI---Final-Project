import { describe, expect, it } from "vitest";
import type { Agent } from "../api/types";
import { mayOf } from "./may";
import { planOf } from "./place";

const agent = (...asks: string[]) => ({ id: "a", name: "A", does: "", engine: "groq", private: true, asks, skills: [] }) as Agent;

describe("what agents may do", () => {
  it("follows what the agents themselves may ask for", () => {
    const now = mayOf([agent("memory.save", "memory.link"), agent("journal.write"), agent()]);
    expect(now.asks.map((y) => y.key)).toEqual(["memory", "journal"]);
    expect(now.never.map((y) => y.key)).toEqual(["portfolio", "risk", "practice"]);
    expect(mayOf([agent("practice.order")]).never.map((y) => y.key)).not.toContain("practice");
  });
});

describe("the picture", () => {
  it.each([[1_240, 400], [1_240, 330], [820, 470], [358, 0], [390, 0]])("at %s by %s keeps everything inside and apart", (width, tall) => {
    const p = planOf(width, tall, 5, 2, 3), wells = [...p.uses, ...p.asks, ...p.never];
    for (const w of wells) {
      expect(w.x - p.well).toBeGreaterThanOrEqual(0);
      expect(w.x + p.well).toBeLessThanOrEqual(width);
      expect(w.y - p.well).toBeGreaterThanOrEqual(0);
      expect(w.y + p.well).toBeLessThanOrEqual(p.height);
    }
    for (const [n, a] of wells.entries()) for (const b of wells.slice(n + 1)) expect(Math.hypot(a.x - b.x, a.y - b.y)).toBeGreaterThan(2 * p.well + 4);
    // What only the person changes has no gate: it lies behind the closed part of the fence.
    if (!p.narrow) for (const w of p.never) expect(w.y).toBeGreaterThan(p.gate.y + p.gate.r);
    expect(p.fence[0]!.from).not.toEqual(p.fence[1]!.to);
  });
});
