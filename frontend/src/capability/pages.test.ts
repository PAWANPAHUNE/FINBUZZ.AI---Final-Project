import { readFileSync } from "node:fs";
import { describe, expect, test } from "vitest";
import type { Run, Service } from "../api/types";
import { nextSteps } from "./next";
import { search } from "./search";

const about = (id: string, title: string, does: string) => ({ id, title, does, writes: false, private: false, items: [] }) as never;
const services = [
  { name: "Data", capabilities: [about("data.rule", "Market rule on a day", "Transaction taxes and charges"), about("data.find", "Find a share", "By name")] },
  { name: "Tax", capabilities: [about("tax.year", "Tax of a year", "What you owe")] },
] as Service[];

describe("finding a service", () => {
  const found = (text: string) => search(text, services).flatMap((s) => s.capabilities.map((c) => c.id));
  test("a word in the title stands before a word in the text", () => expect(found("tax")).toEqual(["tax.year", "data.rule"]));
  test("every word must be there, in any order and any case", () => {
    expect(found("RULE market")).toEqual(["data.rule"]);
    expect(found("rule gold")).toEqual([]);
  });
  test("the middle of a word is no hit, and no word is everything", () => {
    expect(found("ax")).toEqual([]);
    expect(found("  ")).toHaveLength(3);
  });
});

describe("what can follow a result", () => {
  const run = JSON.parse(readFileSync("src/capability/samples/portfolio-health.json", "utf8")) as Run;
  test("links carry an id and nothing else", () => {
    const steps = nextSteps(run);
    expect(steps.length).toBeGreaterThan(0);
    for (const { to } of steps) expect(to).toMatch(/^\/app\/c\/[a-z_.]+\?(run|file)=[0-9a-f-]{36}$/);
  });
  test("a backtest leads to its checks, and a check to the others", () => {
    const of = (ref: string, data: object) => nextSteps({ ...run, ref, result: { ...run.result, payload: { ...run.result!.payload, data } } } as Run).map((s) => s.to);
    const at = (name: string) => `/app/c/backtest.${name}?run=${run.id}`;
    expect(of("backtest.run", { try_id: 3 }).slice(0, 4)).toEqual(["robust", "unseen", "expert", "evidence"].map(at));
    expect(of("backtest.robust", { try_id: 3 }).slice(0, 3)).toEqual(["unseen", "expert", "evidence"].map(at));
    expect(of("backtest.run", {})).toHaveLength(1);
  });
  test("nothing follows a run without an answer", () => expect(nextSteps({ ...run, status: "failed" })).toEqual([]));
});
