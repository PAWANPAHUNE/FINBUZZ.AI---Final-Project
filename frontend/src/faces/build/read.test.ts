import { describe, expect, it } from "vitest";
import type { Answer } from "../../api/types";
import build from "../samples/build__portfolio.build.json";
import contribute from "../samples/build__portfolio.contribute.json";
import rebalance from "../samples/build__portfolio.rebalance.json";
import { readPlans } from "./read";

const answer = (s: { result: { payload: unknown; status: string; reason_code: string } }) =>
  ({ ...(s.result.payload as object | null), status: s.result.status, reason_code: s.result.reason_code }) as Answer;

describe("the plan of what to buy and sell", () => {
  it("has the three plans the answer offers, each with its own aim and orders", () => {
    const { plans } = readPlans(answer(build));
    expect(plans.map((p) => p.aim)).toEqual(["Change as little as possible", "Spread the money evenly", "Smallest loss in the worst weeks of the past"]);
    expect(plans[0]).toMatchObject({ ordersText: "5", movedText: "₹72,411.80", chargesText: "₹88" });
    expect(plans[0]!.trades).toHaveLength(5);
    expect(plans[1]!.trades).toHaveLength(8);
  });

  it("says what a plan means in at most fourteen words", () => {
    const verdicts = [readPlans(answer(build)).plans[0]!.verdict, readPlans(answer(contribute)).plans[0]!.verdict];
    expect(verdicts).toEqual(["5 orders bring you within your limit on banks.", "5 orders put your new money to work."]);
  });

  it("says when the charges leave the brokerage out", () => {
    expect(readPlans(answer(build)).noBrokerage).toBe(true);
    expect(readPlans(answer(contribute)).noBrokerage).toBe(true);
  });

  it("says of each trade what it is and why, from the answer only", () => {
    const hdfc = readPlans(answer(build)).plans[0]!.trades.find((t) => t.symbol === "HDFCBANK")!;
    expect(hdfc).toMatchObject({ side: "sell", sharesText: "31 shares", valueText: "₹26,653.80", priceText: "₹859.80", chargesText: "₹32.13" });
    expect(hdfc.why).toContain("your limit on banks");
    expect(hdfc.why).toContain("at most 20%");
    expect(hdfc.from).toBe("15%");
    expect(hdfc.to).toBe("7%");
  });

  it("keeps cash as a holding before and after", () => {
    const cash = readPlans(answer(build)).plans[0]!.slots.find((s) => s.symbol === "cash")!;
    expect(cash).toMatchObject({ now: 0, after: 1.03, afterText: "1%", afterMoneyText: "₹3,627.66" });
  });

  it("shows new money as cash that flows into the shares", () => {
    const plan = readPlans(answer(contribute)).plans[0]!;
    expect(plan.trades.every((t) => t.side === "buy")).toBe(true);
    expect(plan.slots.find((s) => s.symbol === "cash")!.nowText).toBe("7%");
    expect(plan.slots.find((s) => s.symbol === "INFY")!.name).toBe("Infosys");
  });

  it("says in words why there is no plan", () => {
    const none = readPlans(answer(rebalance));
    expect(none.plans).toEqual([]);
    expect(none.why).toBe("No wished shares are saved or entered, so there is nothing to move towards.");
  });
});
