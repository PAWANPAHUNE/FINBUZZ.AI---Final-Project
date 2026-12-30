import { describe, expect, it } from "vitest";
import type { Answer } from "../../api/types";
import look from "../samples/journal__journal.look_back.json";
import idea from "../samples/journal__journal.new_idea.json";
import { pack } from "../sectors/metal";
import { storyScene } from "./layout";
import { readJournal } from "./read";

const read = (s: { result: { payload: unknown } }) => readJournal(s.result.payload as Answer).stories[0]!;
const ended = read(look), fresh = read(idea);
const ids = (t: typeof ended) => storyScene(t, 1104).shapes.map((x) => x.id);

describe("the picture of a trade", () => {
  it("puts prices one above the other as they are", () => {
    const { y, height } = storyScene(ended, 1104);
    const order = [ended.target!, ended.entry!, ended.stop!, ended.exit!].map((p) => y(p.at));
    expect([...order].sort((a, b) => a - b)).toEqual(order);
    expect(order[0]).toBeGreaterThan(0);
    expect(order.at(-1)).toBeLessThan(height);
  });

  it("draws no line of the price when the days between are not known", () => {
    expect(ids(ended)).not.toContain("price");
    expect(ids(ended).some((i) => i.startsWith("between"))).toBe(true);
  });

  it("draws the line when they are, however many days", () => {
    const path = Array.from({ length: 400 }, (_, i) => ({ at: 1300 + (i % 50), shown: "", day: "" }));
    const { shapes } = storyScene({ ...ended, path }, 1104);
    expect(shapes.some((x) => x.id === "price")).toBe(true);
    expect(pack(shapes, new Float32Array(96 * 4), new Float32Array(96 * 4))).toBe(shapes.reduce((n, x) => n + Math.max(x.path.length - 1, 1), 0));
  });

  it("draws no silver for an idea: nothing has happened", () => {
    expect(storyScene(fresh, 1104).shapes.every((x) => x.gold)).toBe(true);
  });
  it("fits the height that a page gives it", () => {
    const s = storyScene(ended, 1104, 300);
    expect(s.height).toBe(300);
    for (const p of [ended.stop!, ended.target!, ended.entry!, ended.exit!]) expect(s.y(p.at)).toBeGreaterThan(20), expect(s.y(p.at)).toBeLessThan(270);
  });
});
