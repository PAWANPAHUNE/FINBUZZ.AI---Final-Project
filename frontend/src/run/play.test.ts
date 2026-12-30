import { describe, expect, it } from "vitest";
import { clockText, Play, speedName, speedsFor } from "./play";

describe("the clock of a replay", () => {
  it("runs at its speed and stops at the end", () => {
    const p = new Play(40_000, 4);
    p.go(1000);
    expect(p.at(2000)).toBe(4000);
    expect(p.at(99_000)).toBe(40_000);
    expect(p.isOver(99_000)).toBe(true);
  });
  it("keeps its place when the speed changes or it is stopped", () => {
    const p = new Play(40_000, 4);
    p.go(0);
    p.pace(8, 1000);
    expect(p.at(1000)).toBe(4000);
    expect(p.at(2000)).toBe(12_000);
    p.stop(2000);
    expect(p.at(9000)).toBe(12_000);
    expect(p.runs).toBe(false);
  });
  it("begins anew after the end, and goes to any place", () => {
    const p = new Play(1000, 1);
    p.seek(1000, 0);
    p.go(0);
    expect(p.at(100)).toBe(100);
    p.seek(700, 100);
    expect(p.at(200)).toBe(800);
    p.seek(9000, 0);
    expect(p.at(0)).toBe(1000);
  });
});

it("stays at the end after it has played to the end", () => {
  const p = new Play(1000, 1);
  p.go(0);
  p.stop(5000);
  expect(p.at(9000)).toBe(1000);
  expect(p.isOver(9000)).toBe(true);
});

describe("the speeds offered", () => {
  it("lets a run be seen in eight to sixteen seconds, and always at its true speed", () => {
    expect(speedsFor(42_286)).toEqual([1, 4, 8]);
    expect(speedsFor(300_000)).toEqual([1, 32, 64]);
    expect(speedsFor(12_000)).toEqual([1, 2]);
  });
  it("slows down what was too quick to be seen", () => expect(speedsFor(800)).toEqual([1 / 16, 1 / 8, 1]));
  it("has none for what took no time that was recorded", () => expect(speedsFor(40)).toEqual([]));
  it("says them in words", () => expect([1, 4, 1 / 8].map(speedName)).toEqual(["True speed", "4 times faster", "8 times slower"]));
});

it("writes the time as a clock, and short ones exactly", () => {
  expect([clockText(14_400, 42_286), clockText(65_000, 300_000), clockText(420, 806)]).toEqual(["0:14", "1:05", "0.42 s"]);
});
