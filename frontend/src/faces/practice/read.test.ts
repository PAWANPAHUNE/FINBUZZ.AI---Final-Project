import { describe, expect, it } from "vitest";
import type { Answer } from "../../api/types";
import account from "../samples/practice__practice.account.json";
import look from "../samples/practice__practice.look.json";
import next from "../samples/practice__practice.next_day.json";
import order from "../samples/practice__practice.order.json";
import review from "../samples/practice__practice.review.json";
import { readPractice, verdict } from "./read";

const of = (s: { result: { payload: unknown } }) => (s.result.payload ?? {}) as Answer;
const more = {
  "practice.account": of(account), "practice.next_day": of(next), "practice.order": of(order),
  "practice.review": of(review), "practice.look": of(look),
};
const view = readPractice(of(look), more);

describe("the film of the practice market", () => {
  it("has one frame for each evening, with the server's money", () => {
    expect(view.name).toBe("Election 3");
    expect(view.frames.map((f) => f.day)).toEqual(
      ["3 Jun 2024", "4 Jun 2024", "5 Jun 2024", "6 Jun 2024", "7 Jun 2024", "10 Jun 2024"],
    );
    expect(view.frames.at(-1)).toMatchObject({ mineShown: "₹5,05,087.47", indexShown: "₹4,99,898.96" });
    expect([view.cash, view.result, view.percent]).toEqual(["₹4,21,907.47", "₹5,087.47", "1.02%"]);
    expect(view.same).toBe(true);
  });

  it("never puts another account's money into this film", () => {
    expect(JSON.stringify(view)).not.toContain("Try");
    expect(readPractice(of(account), more).name).toBe("Try");
    expect(readPractice(of(account), more).frames).toEqual([]);
    expect(readPractice(of(account), more).money).toBe("₹5,00,000");
  });

  it("puts each holding and each refusal on its day", () => {
    expect(view.held(1)).toEqual([]);
    expect(view.held(2)).toEqual([expect.objectContaining({ symbol: "SBIN", price: "₹780", shares: "100" })]);
    expect(view.held(5)[0]).toMatchObject({ now: "₹831.80", gain: "+₹5,180", gainPercent: "+6.64%" });
    expect(view.held(2)[0]?.now).toBeNull();
    expect(view.events(1).map((e) => e.kind)).toEqual(["refused"]);
    expect(view.events(2).map((e) => e.kind)).toEqual(["bought", "went on"]);
  });

  it("asks for the next day of this replay only", () => {
    expect(view.next).toEqual({ account: "Election 3", days: 1, after: "2024-06-10" });
    expect(readPractice(of(account), more).next).toBeNull();
  });

  it("shows the market only for the evening it belongs to", () => {
    expect(view.market).toMatchObject({ day: "10 Jun 2024", index: "23,259.20", rose: "30", fell: "20" });
    expect(view.market?.best[0]).toEqual({ share: "ULTRACEMCO", move: "+3.47%" });
  });

  it("says in one short sentence whether the evening is good for you", () => {
    expect(verdict(view, 5)).toBe("You are ahead of the market.");
    expect(verdict(view, 0)).toBe("That evening you were level with the market.");
    expect(verdict(readPractice(of(account), more), -1)).toBe("No day played yet. Your practice money is waiting.");
  });

  it("stands without any answer", () => {
    const none = readPractice({} as Answer);
    expect([none.frames.length, none.money, none.market, none.next]).toEqual([0, "not known", null, null]);
  });

  it("keeps the replay's market out of another account", () => {
    expect(readPractice(of(account), more).market).toBeNull();
    expect(readPractice(of(account), more).replay).toBe(false);
  });

  it("stands on the market alone, and can still play on", () => {
    const only = readPractice(of(look));
    expect(verdict(only, -1)).toBe("The index fell that day; most shares rose.");
    expect(only.alone?.length).toBe(120);
    expect(only.next).toEqual({ days: 1, after: "2024-06-10" });
  });

  it("goes on from the latest evening and shows a day played after the review", () => {
    const later = {
      ...of(next),
      facts: [{ label: "Money and shares", value: "506000", unit: "INR", how: "" }],
      data: { ...of(next).data, replay: { begins: "2024-06-03", evening: "2024-06-11", has_ended: false, is_hidden: true } },
    } as Answer;
    const on = readPractice(of(review), { "practice.next_day": later });
    expect(on.next?.after).toBe("2024-06-11");
    expect(on.frames.at(-1)).toMatchObject({ day: "11 Jun 2024", mineShown: "₹5,06,000", indexShown: "not known" });
    expect(on.hidden).toBe(true);
  });
});
