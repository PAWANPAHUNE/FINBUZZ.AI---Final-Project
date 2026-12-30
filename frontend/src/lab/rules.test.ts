import { describe, expect, it } from "vitest";
import run from "../faces/samples/test__backtest.run.json";
import { isName, numberOf, ruleOf, saidOf, sharesOf, withNumber, withRule, withShares } from "./rules";

/** The example of the server, as it is sent. */
const TEXT = `id: above-the-200-day-average
title: Above the 200-day average
market: IN
universe:
  index: NIFTY50
params:
  slow: 200
enter: close > sma(close, slow)
rank_by: change(close, 120)
exit:
  when: close < sma(close, slow)
size:
  weight_percent: 10
limits:
  positions: 10
  most_in_one_percent: 10
rebalance: week
costs:
  broker: {flat: 20}
  slippage_bps: 5
`;

describe("a strategy as words", () => {
  it("reads the rule, its number and the shares of the example", () => {
    expect([ruleOf(TEXT), numberOf(TEXT, "slow"), sharesOf(TEXT)]).toEqual(["trend", "200", "Nifty 50"]);
    expect(isName(TEXT)).toBe(false);
    expect(isName("Above the 200-day average")).toBe(true);
    expect(run.capability).toBe("backtest.run");
  });
  it("changes one number and nothing else", () => {
    const next = withNumber(TEXT, "slow", "150");
    expect(numberOf(next, "slow")).toBe("150");
    expect(next.replace("slow: 150", "slow: 200")).toBe(TEXT);
  });
  it("changes the shares, and shares the money among them", () => {
    const two = withShares(TEXT, "INFY, tcs");
    expect(two).toContain('  symbols: ["INFY", "TCS"]');
    expect(two).toMatch(/weight_percent: 50\n[\s\S]*positions: 2\n {2}most_in_one_percent: 50/);
    expect(sharesOf(two)).toBe("INFY, TCS");
    expect(withShares(two, "Nifty Next 50")).toContain("  index: NIFTYNEXT50");
    expect(withShares(two, "Nifty 50")).toBe(TEXT);
    expect(withShares(TEXT, "INFY")).toMatch(/weight_percent: 95\n[\s\S]*positions: 1\n {2}most_in_one_percent: 100/);
  });
  it("takes another rule for the same shares", () => {
    const high = withRule(withShares(TEXT, "INFY"), "breakout", TEXT);
    expect([ruleOf(high), numberOf(high, "up_days"), numberOf(high, "down_days"), sharesOf(high)]).toEqual(["breakout", "50", "20", "INFY"]);
    expect(high).toContain("id: breakout-infy\n");
    expect(high).not.toContain("slow");
    expect(ruleOf(withRule(high, "trend", TEXT))).toBe("trend");
    // From a saved name it begins with the example's text.
    expect(sharesOf(withRule("My saved one", "pullback", TEXT))).toBe("Nifty 50");
  });
  it("does not guess at rules it does not know", () => {
    const other = TEXT.replace("close > sma(close, slow)", "close > open");
    expect(ruleOf(other)).toBeNull();
    expect(saidOf(other)).toBe("my own rules");
    expect(saidOf(TEXT)).toBe("these rules for Nifty 50: buy when the close is above its average of 200 days, sell when it is below");
  });
});
