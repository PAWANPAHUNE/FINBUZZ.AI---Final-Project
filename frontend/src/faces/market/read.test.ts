import { describe, expect, it } from "vitest";
import type { Answer } from "../../api/types";
import breadth from "../samples/market__market.breadth.json";
import regime from "../samples/market__market.regime_daily.json";
import top from "../samples/market__market.top_risk.json";
import up from "../samples/market__market.uptrends.json";
import posture from "../samples/market__risk.posture.json";
import { litOf, readMarket, verdict } from "./read";

const of = (s: { result: { payload: unknown } }) => s.result.payload as Answer;
const more = {
  "market.regime_daily": of(regime), "market.top_risk": of(top),
  "market.uptrends": of(up), "risk.posture": of(posture),
};
const view = readMarket(of(breadth), more);

describe("the field of the market", () => {
  it("lights as many lamps as the answer's share of the members it could judge", () => {
    expect([view.lamps, view.lit]).toEqual([50, 33]);
    expect([view.above, view.judged, view.zone, view.day]).toEqual(["66%", "50 shares", "Healthy", "24 Dec 2026"]);
    expect(view.index).toBe("Nifty 50");
    expect([view.weekAgo, view.monthAgo]).toEqual(["72%", "74%"]);
  });

  it("keeps a day of the past with its own figure", () => {
    expect(view.series.length).toBe(250);
    expect(view.series.at(-1)).toEqual({ day: "24 Dec 2026", shown: "66%", at: 66 });
    expect(litOf(null, 50)).toBeNull();
    expect(litOf(0, 50)).toBe(0);
  });

  it("sets the other readings beside it, in words and without codes", () => {
    expect(view.uptrend).toMatchObject({ shown: "8%", lit: 4, zone: "Cautious" });
    expect(view.risk).toMatchObject({ shown: "50.90", zone: "Orange" });
    expect(view.ceiling).toMatchObject({ shown: "40%", posture: "only make positions smaller" });
    expect(view.ceiling?.without).toEqual(["Breadth", "Shares in an uptrend", "Health of the sectors"]);
    expect(JSON.stringify(view)).not.toContain("NEW_ENTRY");
  });

  it("takes the ceiling of the posture only without the daily reading, in plain words", () => {
    const other = readMarket(of(breadth), { "risk.posture": of(posture) });
    expect(other.ceiling).toMatchObject({ shown: "73%", posture: "new entry allowed" });
  });

  it("draws nothing for what is not there", () => {
    const empty = readMarket({ status: "partial" } as Answer);
    expect([empty.lit, empty.lamps, empty.above]).toEqual([null, null, "not known"]);
    expect([empty.uptrend, empty.risk, empty.ceiling, empty.series.length]).toEqual([null, null, null, 0]);
  });

  it("says what it means in at most 14 words", () => {
    expect(verdict(view.share, view.month)).toBe("Most big shares are holding up, but fewer than a month ago.");
    expect(verdict(30, 20, "That day")).toBe("That day fewer than half of shares held up, though more than a month before.");
    expect(verdict(null, null)).toBe("How many shares are holding up is not known.");
    expect(view.truly).toBe("8%");
  });

  it("draws a wide index with fewer lights and does not call its shares big", () => {
    const wide = {
      data: { index: "NIFTY500" },
      facts: [
        { label: "Members that could be judged", value: 496, unit: "shares", how: "" },
        { label: "Above the 200-day average", value: 45, unit: "%", how: "" },
      ],
    } as unknown as Answer;
    const read = readMarket(wide);
    expect([read.drawn, read.lit, read.judged]).toEqual([50, 23, "496 shares"]);
    expect(verdict(read.share, 30, undefined, read.big)).toBe("Fewer than half of shares are holding up, though more than a month ago.");
    expect(verdict(66, 74, undefined, false)).toBe("Most shares are holding up, but fewer than a month ago.");
  });
});
