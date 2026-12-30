import { expect, test } from "vitest";
import type { Story } from "./harness";
import agent from "./samples/stories/agent.json";
import cost from "./samples/stories/cost.json";
import failed from "./samples/stories/failed.json";
import health from "./samples/stories/health.json";
import order from "./samples/stories/order.json";
import { countsOf, silverMarks, silverSays } from "./counts";

const all = { agent, cost, failed, health, order } as unknown as Record<string, Story>;
const words = (text: string) => text.split(/\s+/).length;

test("the line is at most eight words, whatever ran", () => {
  for (const [name, s] of Object.entries(all)) expect([name, words(silverSays(s))]).toEqual([name, expect.toSatisfy((n: number) => n <= 8)]);
});

test("where only code worked it says so, with the sources it really read", () => {
  const s = all.health!, { sources } = countsOf(s);
  expect(s.made_by!.by).toBe("code");
  expect(sources).toBe(s.made_by!.sources.filter((n) => n !== "You").length);
  expect(silverSays(s)).toBe(`Worked out by code alone, from ${sources} sources`);
});

test("with agents it counts what is saved in the run and what became of the figures", () => {
  const s = all.agent!, { services } = countsOf(s);
  expect(services).toBe(new Set(s.work.filter((t) => t.kind === "service" && t.state === "done").map((t) => t.uses)).size);
  expect(silverSays(s)).toContain(`${services} service`);
  expect(silverSays({ ...s, checks: { ...s.checks, proven: 4, removed: null, not_checked: null } })).toContain("every figure checked");
  expect(silverSays({ ...s, checks: { ...s.checks, proven: 4, not_checked: 2 } })).toContain("2 figures not checked");
  expect(silverSays({ ...s, checks: { ...s.checks, proven: null, removed: null, not_checked: null } })).not.toContain("checked");
});

test("a run that failed claims no work, and one that goes on says its step", () => {
  expect(silverSays(all.failed!)).not.toMatch(/service|checked|code/);
  const s = all.agent!;
  expect(silverSays({ ...s, made_by: null, run: { ...s.run, over: false, status: "running", progress: "Reading the prices …" } })).toBe("Reading the prices");
});

test("the marks are those of places that the run went to", () => {
  expect(silverMarks(all.health!)[0]!.name).toBe(all.health!.work.find((t) => t.kind === "service")!.title);
  expect(silverMarks(all.agent!, 3).length).toBeLessThanOrEqual(3);
});
