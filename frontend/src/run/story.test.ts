import { expect, test } from "vitest";
import type { Run, Step } from "../api/types";
import { recorded } from "./recorded";
import { flat, storyOf, took, writing } from "./story";

const names = { services: new Map([["sums.loan", "Loan payment"], ["memory.save", "Remember this"]]) };

test("a long task reads as one line for each step, with what came of it", () => {
  const { last } = recorded("long");
  const lines = storyOf(last, names);
  expect(lines[0]!.what).toBe("Looked through your notes");
  expect(lines[1]!.words).toBe("First I look for what works out a loan.");
  const by = (ref: string) => lines.find((l) => l.ref === ref)!;
  expect(by("r4")).toMatchObject({ what: "Loan payment", came: "The payment is ₹43,391.16 a month.", state: "done" });
  expect(by("r4").kept!.answer.sources.length).toBeGreaterThan(0);
  expect(by("r5b")).toMatchObject({ what: "Worked out 240 - 180", came: "= 60" });
  // The wrong call is there, with its reason.
  const wrong = lines.filter((l) => l.state === "failed");
  expect(wrong).toHaveLength(1);
  expect(wrong[0]!.came).toMatch(/^Months: Input should be greater than or equal to 1/);
  // The question to the person stands inside the step that asked.
  expect(by("r7")).toMatchObject({ what: "Remember this", approved: true });
  expect(by("r7").inside.map((l) => l.what)).toEqual(["Asked for your yes"]);
  expect(lines.at(-1)!.what).toBe("Wrote the answer");
  // Nothing is lost and nothing is doubled.
  expect(flat(lines)).toHaveLength(last.steps.length);
});

test("a no is the person's, not a fault", () => {
  const lines = storyOf(recorded("refused").last, names);
  expect(lines.find((l) => l.state === "refused")).toMatchObject({ what: "You said no to “Remember this”", came: "It was not done." });
  expect(lines.some((l) => l.state === "failed" || l.approved)).toBe(false);
});

test("what is not saved yet but has steps inside is at work now, and after a stop it is not", () => {
  const { last } = recorded("long");
  const until = last.steps.findIndex((s) => s.name === "asked you");
  const open = { ...last, status: "paused", steps: last.steps.slice(0, until + 1) } as Run;
  expect(storyOf(open, names).at(-1)).toMatchObject({ state: "now", what: "At work" });
  expect(storyOf({ ...open, status: "cancelled" }, names).at(-1)).toMatchObject({ state: "skipped", what: "Not finished" });
});

test("a plain question: a sum, and the check of the numbers", () => {
  expect(storyOf(recorded("plain").last).map((l) => [l.what, l.came])).toEqual([
    ["Chose what to do next", ""], ["Worked out 1500 * 100", "= 1,50,000"], ["Wrote the answer", ""],
    ["Looked for the proof of every number", "Each one that was looked at has it. Whole numbers up to 10 are not looked at."],
  ]);
});

test("a helper's steps stand inside the step that asked for it, and are named", () => {
  const { last } = recorded("long");
  const like = (key: string, id: number, more: Partial<Step>) => ({ ...last.steps[0]!, id, key, kind: "tool", request: {}, response: {}, ...more }) as Step;
  const steps = [
    like("turn:1:do:0:h:turn:1:do:0:step:1:prices", 1, { name: "prices" }),
    like("turn:1:do:0:h:turn:1:do:0", 2, { name: "use", request: { agent: "tax", arguments: "{\"name\":\"sums.loan\"}" }, response: { told: { ref: "h1.r1" }, results: [{ ref: "h1.r1", uses: "sums.loan", title: "Loan payment", answer: { headline: "Good" }, sources: [] }] } }),
    like("turn:1:do:0", 3, { name: "helper", request: { agent: "master-orchestrator", arguments: "{\"task\":\"x\"}" }, response: { told: { agent: "tax", says: "s", results: [{}] }, results: [{ ref: "h1.r1" }] } }),
  ];
  const [helper, ...rest] = storyOf({ ...last, steps }, { agents: new Map([["tax", "Tax"]]) });
  expect(rest).toEqual([]);
  expect(helper).toMatchObject({ what: "Gave a part of the task to Tax", came: "Came back with 1 result.", ref: "" });
  expect(helper!.inside[0]).toMatchObject({ who: "Tax", ref: "h1.r1", came: "Good" });
  expect(helper!.inside[0]!.inside[0]!.what).toBe("Prices");
});

test("a workflow: each step by its title, a left out one with its reason", () => {
  const base = recorded("long").last;
  const like = (key: string, id: number, response: object, request = {}) => ({ ...base.steps[0]!, id, key, kind: "tool", name: key.split(":")[1], request, response }) as Step;
  const run = {
    ...base, kind: "workflow", status: "running", input: { workflow: { steps: [{ id: "size", uses: "a.b" }, { id: "news", uses: "c.d" }, { id: "keep", uses: "e.f" }] } },
    steps: [
      { ...like("size:step:1:prices", 1, {}), name: "prices" },
      like("flow:size", 2, { status: "done", title: "Position size", answer: { headline: "63 shares", facts: [] }, sources: [] }, { uses: "a.b" }),
      like("flow:news", 3, { status: "skipped", reason: "no source" }, { uses: "c.d" }),
      { ...like("ask:keep:abc", 4, { id: "x" }), kind: "check", name: "asked you" },
    ],
  } as unknown as Run;
  expect(storyOf(run).map((l) => [l.what, l.came, l.state, l.inside.length])).toEqual([
    ["Position size", "63 shares", "done", 1], ["News", "Left out: no source", "skipped", 0], ["Keep", "", "now", 1],
  ]);
});

test("the record of somebody else holds no words, and still reads", () => {
  for (const name of ["compare", "long", "refused"]) {
    const { last } = recorded(name);
    const emptied = { ...last, steps: last.steps.map((s) => ({ ...s, request: {}, response: {} })) };
    const lines = storyOf(emptied as Run);
    expect(lines.map((l) => l.what)).toContain("Used a service");
    // Nobody can tell from it what came of a step, or whether the answer to a question was yes.
    expect(lines.filter((l) => !l.what || l.came || l.approved || l.state !== "bare")).toEqual([]);
  }
});

test("a model step whose words were taken out after a day did not give no answer", () => {
  const { last } = recorded("ask"), steps = last.steps.map((s) => (s.kind === "model" ? { ...s, response: { text: "" } } : s));
  const lines = storyOf({ ...last, steps } as Run).filter((l) => l.step?.kind === "model");
  expect(lines.length).toBeGreaterThan(0);
  for (const l of lines) expect(l.state).toBe("bare");
});

test("a service that failed quietly is a failed step, with its reason", () => {
  const { last } = recorded("long"), step = last.steps.find((s) => s.name === "use")!;
  const quiet = { ...step, response: { told: { about: "x", hushed: true }, left: "The source did not answer" } };
  expect(storyOf({ ...last, steps: [quiet] } as Run)[0]).toMatchObject({ state: "failed", came: "The source did not answer" });
});

test("old words and forms are not shown as being written", () => {
  const { steps } = recorded("long").last;
  expect(writing("First I look for", steps.slice(0, 2))).toBe("");
  expect(writing("{\"thought\": \"I", steps)).toBe("");
  expect(writing("The interest is {{r4.1}} and {{r5", steps)).toBe("The interest is [filled in later] and ");
});

test("times read as a person says them", () => {
  expect([3, 640, 12_400, 151_000].map(took)).toEqual(["under 0.1 s", "0.6 s", "12 s", "2 min 31 s"]);
});
