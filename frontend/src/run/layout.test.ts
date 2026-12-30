import { describe, expect, it } from "vitest";
import type { Story } from "./harness";
import { layOut, ringOf, wayOf } from "./layout";
import agent from "./samples/stories/agent.json";
import health from "./samples/stories/health.json";
import { placesOf, type Place } from "./scene";

const places = placesOf(agent as unknown as Story);
const many = (n: number): Place[] => Array.from({ length: n }, (_, k) => ({ id: `service:${k}`, kind: "service" as const, name: `Service ${k}` }));

describe.each([[1240, 560], [1100, 460], [960, 460], [358, 600]])("the places at %d by %d", (w, h) => {
  it("stand inside, and not on each other", () => {
    for (const set of [places, placesOf(health as unknown as Story), many(12)]) {
      const { core, at } = layOut(set, w, h), all = [core, ...at.values()];
      for (const p of all) expect(p.x - p.r >= 0 && p.x + p.r <= w && p.y - p.r >= 0 && p.y + p.r <= h, `${p.x},${p.y}`).toBe(true);
      all.forEach((a, i) => all.slice(i + 1).forEach((b) => expect(Math.hypot(a.x - b.x, a.y - b.y)).toBeGreaterThan(a.r + b.r)));
    }
  });
  it("do not move when a later one arrives", () => {
    const before = layOut(places.slice(0, 3), w, h).at, after = layOut(places, w, h).at;
    for (const [id, p] of before) expect(after.get(id)).toEqual(p);
  });
});

it("says how many have no room, and leads their ways to that place", () => {
  const { at, more, seat } = layOut(many(12), 1240, 460);
  expect(more).toBeGreaterThan(0);
  expect(at.size + more).toBe(12 + 1);
  expect(seat("service:11")).toBe(at.get("more"));
});

it("runs smoothly from one place to the other", () => {
  const way = wayOf({ x: 10, y: 10, r: 5 }, { x: 210, y: 90, r: 5 }, 1240);
  expect(way.at(0)).toEqual({ x: 10, y: 10 });
  expect(way.at(1)).toEqual({ x: 210, y: 90 });
  expect(way.at(0.5).x).toBeCloseTo(110);
  expect(way.d.startsWith("M10 10C")).toBe(true);
});

it("does not draw through a name, and a drop passes behind it", () => {
  const way = wayOf({ x: 100, y: 50, r: 27, ends: 260 }, { x: 900, y: 120, r: 27 }, 1240);
  expect(way.d.startsWith("M260 50C")).toBe(true);
  expect(way.at(0)).toEqual({ x: 100, y: 50, under: true });
  expect(way.at(0.1).y).toBe(50);
  expect(way.at(1)).toEqual({ x: 900, y: 120 });
});

it("puts the figures around the drop, the first one on top", () => {
  const ring = ringOf(4, { x: 100, y: 100, r: 50 });
  expect(ring).toHaveLength(4);
  expect(ring[0]!.y).toBeLessThan(100 - 50);
  expect(Math.round(ring[0]!.x)).toBe(100);
});

describe.each([[1240, 560], [872, 420], [1100, 460]])("the streams at %d by %d", (w, h) => {
  const set = [...many(6).map((p, k) => ({ ...p, name: ["Exposure and concentration", "Crisis replay", "Health of a portfolio"][k % 3]! })), ...["A", "B", "C"].map((n): Place => ({ id: `source:${n}`, kind: "source", name: n }))];
  const { at, way } = layOut(set, w, h), tools = [...at].filter(([id]) => id.startsWith("service:"));
  const names = tools.map(([, s]) => ({ from: s.x + s.r + 12, to: s.ends! - 12, y: s.y }));
  const crossed = (from: string, to: string) => {
    const on = way(from, to)!, from_ = at.get(from);
    return Array.from({ length: 200 }, (_, k) => on.at(k / 199)).filter((p) => !p.under && names.some((n) => n.y !== from_?.y && p.x > n.from && p.x < n.to && Math.abs(p.y - n.y) < 20));
  };
  it("cross no name on the way to a source", () => {
    for (const [tool] of tools) for (const s of ["source:A", "source:B", "source:C"]) expect(crossed(tool, s), `${tool}>${s}`).toEqual([]);
  });
  it("pass between two tools when the Core reads a source itself", () => {
    const on = way("core", "source:A")!, wells = tools.map(([, s]) => s);
    expect(crossed("core", "source:A")).toEqual([]);
    for (let k = 0; k <= 200; k++) { const p = on.at(k / 200); if (!p.under) for (const s of wells) expect(Math.hypot(p.x - s.x, p.y - s.y)).toBeGreaterThan(s.r); }
  });
  it("go round the wells from a helper to a tool of the same column", () => {
    const on = way("service:1", "service:2")!, others = tools.filter(([id]) => !["service:1", "service:2"].includes(id));
    for (let k = 0; k <= 100; k++) { const p = on.at(k / 100); for (const [, s] of others) expect(Math.hypot(p.x - s.x, p.y - s.y)).toBeGreaterThan(s.r); }
  });
});
