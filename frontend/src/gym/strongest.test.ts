import { expect, it } from "vitest";
import { askedOf } from "./missions";
import type { Story } from "../run/harness";
import agent from "../run/samples/stories/agent.json";
import failed from "../run/samples/stories/failed.json";
import repair from "../run/samples/stories/repair.json";
import { speaks, strengthOf, strongestOf } from "./strongest";

const of = (s: unknown) => s as Story;

it("puts the job with many services before the loan with one", () => expect(strengthOf(of(agent))).toBeGreaterThan(strengthOf(of(repair))));
it("counts a yes and a helper", () => {
  const plain = of(repair), yes = { ...plain, yours: [{ id: "a", says: "", state: "yes" as const, asked_at: "", decided_at: null, turn: null }] };
  expect(strengthOf(yes)).toBeGreaterThan(strengthOf(plain));
});
it("never shows a job without an answer, or one that still goes on", () => {
  expect(strengthOf(of(failed))).toBe(0);
  expect(strengthOf({ ...of(agent), run: { ...of(agent).run, over: false, status: "running" } })).toBe(0);
});

const run = (text: string) => ({ id: "x", status: "done", result: { status: "ok", payload: { headline: text }, sources: [] } }) as never;
it("knows an answer in words from a line of a table", () => {
  expect(speaks("Put in ₹12,304 each month to reach ₹12,00,000 in 6 years.")).toBe(true);
  for (const none of ["Value of “Example”: ₹3,54,502.20", "I could not check “Main”, because it is empty.", "What Finbuzz worked out", ""]) expect(speaks(none), none).toBe(false);
});
it("shows the job with an answer in words before the larger one without", () => {
  const large = { id: "large", story: of(agent), run: run("**Value of “Example”:** ₹3,54,502.20") }, small = { id: "small", story: { ...of(repair), answer_refs: [] }, run: run("₹12,000 a month is not enough for it.") };
  expect(strongestOf([large, small])).toBe("small");
  expect(strongestOf([large])).toBeNull();
  expect(strongestOf([{ ...small, run: undefined }])).toBeNull();
});

it("shortens a job to what it asks, not to where it looks", () => {
  expect(askedOf("Look at my saved portfolio “Example”. Name the three things that could hurt it most: in the weight of single shares. Say why.")).toBe("Look at my saved portfolio “Example”. Name the three things that could hurt it most");
  expect(askedOf("How much of my money is in banks? Answer in one line.")).toBe("How much of my money is in banks?");
});
