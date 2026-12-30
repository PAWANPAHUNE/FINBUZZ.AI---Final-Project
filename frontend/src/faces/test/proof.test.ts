import { describe, expect, it } from "vitest";
import type { Answer } from "../../api/types";
import evidence from "../samples/test__backtest.evidence.json";
import robust from "../samples/test__backtest.robust.json";
import { beadFor, readLuck, readTries, swarm } from "./proof";

const luck = readLuck(robust.result.payload as unknown as Answer)!, tries = readTries(evidence.result.payload as unknown as Answer)!;

describe("the checks against luck", () => {
  it("says the chance and what it means, in the server's figures", () => {
    expect([luck.figure, luck.verdict, luck.passed, luck.own]).toEqual(["46%", "Luck explains this result as well as your rules do.", "4 of 6 checks passed", { at: 10.77, text: "10.77%" }]);
  });
  it("has one drop for each other way it was tried", () => {
    expect(luck.lanes.map((l) => [l.name, l.beads.length])).toEqual([["With other numbers", 8], ["At twice the costs", 1], ["Begun on later days", 12]]);
    expect(luck.lanes[0]!.beads[0]).toEqual({ at: 10.39, text: "10.39%", says: "slow at 160" });
  });
  it("is nothing without those tables", () => expect(readLuck({} as Answer)).toBeNull());
});

describe("every try", () => {
  it("counts them and keeps the unseen days shut", () => {
    expect([tries.figure, tries.tries.length, tries.strategy]).toEqual(["17", 17, "Above the 200-day average"]);
    expect(tries.verdict).toBe("Every try makes luck likelier. It stands at 46% now.");
    expect(tries.unseen).toEqual({ from: "19 Oct 2022", to: "29 Dec 2023", looked: false, said: "" });
  });
});

it("no two drops of a lane lie on each other", () => {
  const at = swarm([10, 11, 12, 12, 13, 40, 41], 20);
  at.forEach((a, i) => at.slice(i + 1).forEach((b) => expect(Math.hypot(a.x - b.x, a.y - b.y)).toBeGreaterThanOrEqual(20)));
});

it("every drop stays in its lane", () => {
  const lanes = luck.lanes.map((l) => l.beads.map((b) => (b.at + 2) / 20));
  for (const lane of [60, 90, 140]) {
    const size = beadFor(lanes, 900, lane);
    expect(size).toBeGreaterThan(10);
    for (const l of lanes) for (const p of swarm(l.map((x) => x * 900), size + 2)) expect(Math.abs(p.y) + size / 2).toBeLessThanOrEqual(lane / 2);
  }
});
