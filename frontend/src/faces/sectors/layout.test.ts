import { describe, expect, it } from "vitest";
import type { Answer } from "../../api/types";
import rotation from "../samples/sectors__sectors.rotation.json";
import { sceneOf } from "./layout";
import { pack } from "./metal";
import { readSectors, SPANS } from "./read";

const view = readSectors({ ...(rotation.result.payload as object), as_of: rotation.result.as_of } as Answer);
const marked = { big: ["Pharma", "Metal", "Energy"], coming: ["Energy"], chosen: "" };

// Wide, and wide in a low window. Narrow, the height is that of its lanes.
describe.each([[1104, 440], [1104, 230], [848, 440], [326, 440]])("the sectors at %i by %i", (width, high) => {
  it.each(SPANS)("puts what beat the Nifty 50 on one side and the rest on the other over %s", (span) => {
    const s = sceneOf(view.sectors, span, width, marked, high);
    for (const spot of s.spots) {
      const out = s.upright ? spot.x - s.level : s.level - spot.y;
      expect(Math.sign(out)).toBe(Math.sign(spot.sector.spans[span].apart!));
      expect(spot.x - spot.r).toBeGreaterThanOrEqual(0);
      expect(spot.x + spot.r).toBeLessThanOrEqual(width);
      expect(spot.y - spot.r).toBeGreaterThanOrEqual(0);
      expect(spot.y + spot.r).toBeLessThanOrEqual(s.height);
    }
    // Further ahead is never drawn less far out.
    const out = s.spots.map((p) => (s.upright ? p.x : -p.y));
    expect([...out].sort((a, b) => b - a)).toEqual(out);
  });

  it("lets the drops of a sector on its way back climb one by one", () => {
    for (const apart of [-3, -8, -13, -30]) {
      const other = view.sectors.map((x) => (x.name === "Energy" ? { ...x, spans: { ...x.spans, "3 months": { ...x.spans["3 months"], apart } } } : x));
      const s = sceneOf(other, "3 months", width, marked, high);
      const [drop] = s.shapes.find((x) => x.id === "Energy drop")!.path;
      const small = s.shapes.filter((x) => x.id.startsWith("Energy climbs")).map((x) => x.path[0]!);
      expect(small.length).toBeGreaterThan(0);
      small.forEach((a, i) => [...small.slice(i + 1), drop!].forEach((b) =>
        expect(Math.hypot(a[0] - b[0], a[1] - b[1]) - a[2] - b[2]).toBeGreaterThan(s.upright ? 6 : 12)));
    }
  });

  it.each(SPANS)("leaves the names apart, and room for them below, over %s", (span) => {
    const s = sceneOf(view.sectors, span, width, marked, high);
    if (s.upright) return;
    // Measured in the picture: a letter of a name is at most 8 pixels wide.
    s.spots.slice(1).forEach((b, i) => expect(b.at - s.spots[i]!.at - (b.name.length + s.spots[i]!.name.length) * 4).toBeGreaterThan(8));
    expect(s.height - s.level).toBeGreaterThanOrEqual(60);
    expect(s.level).toBeGreaterThanOrEqual(60);
  });

  it("draws no drop for a sector whose move is not known", () => {
    const gap = view.sectors.map((x) => (x.name === "Auto" ? { ...x, spans: { ...x.spans, "3 months": { apart: null, shown: "not known", value: null } } } : x));
    const s = sceneOf(gap, "3 months", width, marked, high);
    expect(s.spots.at(-1)).toMatchObject({ name: "Auto", way: null });
    expect(s.shapes.some((x) => x.id.startsWith("Auto"))).toBe(false);
  });

  it("has room for every shape in the lists of the shader", () => {
    const s = sceneOf(view.sectors, "3 months", width, { ...marked, coming: view.sectors.map((x) => x.name) });
    const parts = s.shapes.reduce((n, x) => n + Math.max(x.path.length - 1, 1), 0);
    expect(pack(s.shapes, new Float32Array(96 * 4), new Float32Array(96 * 4))).toBe(parts);
  });
});
