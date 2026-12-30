import { describe, expect, it } from "vitest";
import type { Answer } from "../../api/types";
import size from "../samples/size__risk.position_size.json";
import check from "../samples/size__risk.check_trade.json";
import cost from "../samples/size__risk.true_cost.json";
import { readSize } from "./read";

const answer = (s: { result: { payload: unknown } }) => s.result.payload as Answer;

describe("how many shares, and what it costs to be wrong", () => {
  it("reads the number, the loss and what set them", () => {
    const v = readSize(answer(size));
    if (v.kind !== "size") throw new Error(v.kind);
    expect(v.verdict).toBe("Buy at most 63 shares; your accepted risk sets that.");
    expect(v).toMatchObject({ shares: 63, lossText: "₹4,935", chargesText: "₹210", entryText: "₹1,500", stopText: "₹1,425", percentText: "0.99%", percent: 0.987 });
    expect(v.rules.map((r) => [r.name, r.sharesText, r.sets])).toEqual([
      ["your accepted risk", "63", true], ["your cash", "332", false], ["your limit on one share", "83", false], ["your saved limit on one share", "106", false],
    ]);
  });

  it("reads the bill of a trade by itself, never mixed into another", () => {
    const v = readSize(answer(cost), { "risk.position_size": answer(size) });
    if (v.kind !== "cost") throw new Error(v.kind);
    expect(v.verdict).toBe("The price must reach ₹1,086 before you gain anything.");
    expect(v.totalText).toBe("₹256");
    expect(v.lines[0]).toMatchObject({ name: "STT", text: "₹227" });
    expect(v.lines.map((l) => l.name)).not.toContain("Brokerage");
    const own = readSize(answer(size), { "risk.true_cost": answer(cost) });
    expect(JSON.stringify(own)).not.toMatch(/255.90|₹256/);
  });

  it("reads a check of a trade as reasons to stop and two losses", () => {
    const v = readSize(answer(check));
    if (v.kind !== "check") throw new Error(v.kind);
    expect(v.verdict).toBe("Look again before you order.");
    expect(v.reasons.map((r) => r.about)).toEqual(["Price", "Your rules", "Events"]);
    expect(v.withText).toBe("₹4,747.39");
    expect(v.plannedText).toBe("₹5,000");
  });

  it("says beside the figure when the broker's fee is left out", () => {
    for (const sample of [size, cost]) expect(readSize(answer(sample))).toMatchObject({ without: ", without brokerage" });
  });

  it("says sell for a trade that gains when the price falls", () => {
    const short = answer(size);
    const facts = short.facts.map((f) => (f.label === "Stop" ? { ...f, value: 1575 } : f));
    expect(readSize({ ...short, facts }).verdict).toBe("Sell at most 63 shares; your accepted risk sets that.");
  });

  it("draws nothing for an answer without figures", () => {
    expect(readSize({ headline: "No price." } as Answer).kind).toBe("none");
  });
});
