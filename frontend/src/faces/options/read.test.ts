import { describe, expect, it } from "vitest";
import type { Answer } from "../../api/types";
import strategy from "../samples/options__options.strategy.json";
import protect from "../samples/options__options.protect.json";
import expiry from "../samples/options__options.expiry.json";
import { readOptions } from "./read";

const answer = (s: { result: { payload: unknown } }) => s.result.payload as Answer;

describe("the profit curve", () => {
  it("reads only the answer's points, with its own figures", () => {
    const v = readOptions(answer(strategy))!;
    const [way] = v.ways;
    expect(way!.worstText).toBe("\u2212₹12,350");
    expect(way!.verdict).toBe("Your loss is capped; the gain stops at ₹20,150.");
    expect(v.points.map((p) => p.priceText)).toContain("24,500");
    const at = v.points.find((p) => p.price === 24500)!;
    expect(at.values[way!.series]).toMatchObject({ value: 20150, text: "+₹20,150" });
    expect(v.points.length).toBeLessThan(23);
    expect(v.points[v.start]!.price).toBe(24190);
    expect(v.warn).toContain("margin");
  });

  it("says in words that there is no limit, and draws no figure for it", () => {
    const open = answer(strategy);
    const facts = open.facts.map((f) => (f.label === "Most loss" ? { ...f, value: "no limit" } : f));
    const v = readOptions({ ...open, facts })!;
    expect(v.ways[0]).toMatchObject({ worstText: "No limit", verdict: "There is no limit to what you can lose." });
  });

  it("offers each way of protecting, the put first", () => {
    const v = readOptions(answer(protect))!;
    expect(v.ways.map((w) => w.name)).toEqual(["Do nothing", "Covered call", "Protective put", "Collar"]);
    expect(v.ways[v.first]).toMatchObject({ name: "Protective put", worstText: "\u2212₹81,600" });
    expect(v.ways[v.first]!.verdict).toBe("With a protective put, this is the most you can lose.");
  });

  it("says how far the worst was looked for on the last days", () => {
    const v = readOptions(answer(expiry))!;
    expect(v.ways[0]!.worstText).toBe("\u2212₹1,54,895");
    expect(v.ways[0]!.under).toBe("the most lost within a 5% move");
    expect(v.points[v.start]!.priceText).toBe("24,480");
  });

  it("has no curve for an answer without one", () => {
    expect(readOptions({ headline: "No price.", charts: [] } as unknown as Answer)).toBeNull();
  });
});
