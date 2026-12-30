import { describe, expect, it } from "vitest";
import { dayScene } from "./layout";
import type { Story } from "./read";

const story = (at: number, i: number): Story => ({ at, link: `story ${i}`, when: "", share: "INFY", own: true, kind: "other", tone: "", headline: "" });
const session = (way: -1 | 0 | 1) => ({ day: "24 Dec 2026", move: "", words: "", way });

describe.each([1104, 848, 800, 700, 326])("the line of time at a width of %i", (width) => {
  it("leans the way the market went", () => {
    expect(dayScene({ session: session(-1), stories: [] }, width, "").session.tilt).toBeGreaterThan(0);
    expect(dayScene({ session: session(1), stories: [] }, width, "").session.tilt).toBeLessThan(0);
    expect(dayScene({ session: null, stories: [] }, width, "").session.tilt).toBe(0);
  });

  it("keeps stories in order, apart from each other and before the next opening", () => {
    // Twelve at the same minute, one much later.
    const s = dayScene({ session: session(1), stories: [...Array(9).fill(5), 6000].map(story) }, width, "");
    const gaps = s.beads.slice(1).map((b, i) => b.x - s.beads[i]!.x);
    expect(Math.min(...gaps)).toBeGreaterThanOrEqual(23.9);
    expect(s.beads[0]!.x).toBeGreaterThan(0);
    expect(s.beads.at(-1)!.x).toBeLessThan(s.opening.x - s.opening.r);
  });

  it("keeps the figure on the metal", () => {
    // Measured in the picture: "Nifty 50 −10.25%" takes 314 pixels at its full size when wide, 208 when narrow.
    const { session: s, narrow } = dayScene({ session: session(-1), stories: [] }, width, "");
    expect((narrow ? 208 : 314) * s.fit).toBeLessThanOrEqual(s.long + 1);
    expect((narrow ? 17 : 24) * s.fit).toBeGreaterThanOrEqual(15);
  });

  it("shows the newest when there are too many", () => {
    const s = dayScene({ session: session(1), stories: Array.from({ length: 60 }, (_, i) => story(i * 10, i)) }, width, "");
    expect(s.beads.length).toBeLessThan(60);
    expect(s.beads.at(-1)!.story.link).toBe("story 59");
  });
});
