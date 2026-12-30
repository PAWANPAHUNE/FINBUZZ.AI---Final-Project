import { describe, expect, it } from "vitest";
import type { Story, Turn } from "./harness";
import agent from "./samples/stories/agent.json";
import cost from "./samples/stories/cost.json";
import failed from "./samples/stories/failed.json";
import health from "./samples/stories/health.json";
import order from "./samples/stories/order.json";
import repair from "./samples/stories/repair.json";
import { momentsOf, nameOf, placesOf, sceneAt, sceneNow, stagesOf, timeOf, traceOf, tripsOf } from "./scene";

const of = (s: unknown) => structuredClone(s) as Story;
const turn = (more: Partial<Turn>): Turn => ({
  id: "x", step: null, parent: null, state: "done", kind: "service", agent: null, title: "", asked: null, came: null, why: null, found_by: null,
  uses: null, ref: null, sources: [], day: null, at: null, ms: null, model: null, tokens: null, paid_by: null, model_saw: null, ...more,
});

describe("the time of a run", () => {
  it("begins with the first saved thing and ends with the run", () => {
    const t = timeOf(of(agent));
    // 04:58:25.241 minus 2258 ms, until 04:59:05.269
    expect(Math.round(t.long)).toBe(42_286);
  });
  it("counts from the start of the work when that was recorded", () => {
    const s = of(agent);
    s.run.started_at = "2026-12-26T04:58:22.000000+05:30";
    expect(Math.round(timeOf(s).long)).toBe(43_269);
  });
  it("has every beginning and end once, in order", () => {
    const m = momentsOf(of(agent));
    expect(m).toEqual([...new Set(m)].sort((a, b) => a - b));
    expect(m[0]).toBe(0);
    expect(m.at(-1)).toBe(timeOf(of(agent)).long);
  });
  it("is nothing for a single step whose length nobody recorded", () => expect(timeOf(of(cost)).long).toBe(0));
});

describe("where the work went", () => {
  it("names each service, the calculator and each source once, in the order they were reached", () => {
    expect(placesOf(of(agent)).map((p) => `${p.kind} ${p.name}`)).toEqual([
      "finder All services", "service Price history", "source Yahoo Finance", "sum Calculator", "service True cost of a trade",
      "source Finbuzz's rule book", "service Market rule on a day", "service Indian tax on gains and dividends",
    ]);
  });
  it("shows no place for what the person typed", () => expect(placesOf(of(repair)).some((p) => p.name === "You")).toBe(false));
  it("goes to the sources themselves when one service is the whole run", () => {
    expect(placesOf(of(health)).map((p) => `${p.kind} ${p.name}`)).toEqual([
      "yours What you own", "source NSE (stock exchange)", "source Lists of past index members", "source Yahoo Finance",
    ]);
    expect(placesOf(of(cost)).map((p) => p.name)).toEqual(["Finbuzz's rule book"]);
  });
  it("knows what came back closed, and what brought nothing", () => {
    const trips = tripsOf(of(agent));
    expect(trips.find((t) => t.turn === "turn:3:do:0")).toMatchObject({ from: "core", to: "service:data.prices", behind: ["source:Yahoo Finance"], brings: "closed" });
    expect(trips.find((t) => t.turn === "turn:6:do:0")).toMatchObject({ to: "service:data.rule", brings: "nothing" });
    expect(tripsOf(of(repair)).find((t) => t.turn === "turn:2:do:0")).toMatchObject({ to: "service:sums.loan", behind: [], brings: "figures" });
  });
  it("lets a helper go its own ways", () => {
    const s = of(repair);
    s.work = [
      turn({ id: "turn:1", kind: "model" }),
      turn({ id: "turn:1:do:0", parent: "turn:1", kind: "helper", title: "Asked a specialist", agent: { id: "tax", name: "Tax" } }),
      turn({ id: "h", parent: "turn:1:do:0", kind: "model" }),
      turn({ id: "h:do:0", parent: "h", kind: "service", uses: "tax.india", title: "Indian tax" }),
    ];
    s.plan = [{ id: "part:1", part: "The tax", who: { id: "tax", name: "Tax specialist" }, state: "done", turn: "turn:1:do:0", after: [], asks_you: false }];
    expect(placesOf(s).map((p) => `${p.kind} ${p.name}`)).toEqual(["agent Tax specialist", "service Indian tax"]);
    expect(tripsOf(s).map((t) => `${t.from} > ${t.to}`)).toEqual(["core > agent:part:1", "agent:part:1 > service:tax.india"]);
  });
});

describe("a moment of a run", () => {
  const s = of(agent), end = timeOf(s).long;
  it("thinks only while a model works", () => {
    // 1 s: the notes are looked through. 4 s: the first call of the model.
    expect(sceneAt(s, 1000)).toMatchObject({ core: "reaches", stage: "context" });
    expect(sceneAt(s, 4000)).toMatchObject({ core: "thinks", stage: "work" });
    expect(sceneAt(s, 4000).turn?.id).toBe("turn:1");
  });
  it("never thinks where no model worked", () => {
    for (const one of [health, order, cost]) for (const t of momentsOf(of(one))) expect(sceneAt(of(one), t).core).not.toBe("thinks");
  });
  it("knows what is over and what is under way", () => {
    // turn:4 began at 14.1 s.
    const at = sceneAt(s, 15_000);
    expect(at.done.has("turn:3:do:0")).toBe(true);
    expect(at.done.has("turn:4")).toBe(false);
    expect([...at.going]).toEqual(["turn:4"]);
    expect(at.tokens).toBe(3254 + 222 + 4307 + 209 + 6542 + 188);
  });
  it("ends with what became of it", () => {
    expect(sceneAt(s, end)).toMatchObject({ core: "done", stage: "answer", over: true });
    expect(sceneAt(of(failed), 0)).toMatchObject({ core: "refused", over: true });
  });
  it("waits while the question is open", () => {
    const o = of(order), asked = new Date(o.yours[0]!.asked_at).valueOf() - timeOf(o).from;
    expect(sceneAt(o, asked + 100)).toMatchObject({ core: "waits", stage: "yours" });
    expect(sceneAt(o, asked + 400)).toMatchObject({ core: "reaches", said: { state: "yes" } });
    expect(sceneAt(o, asked - 10).said).toBeNull();
  });
  it("sees an answer that was sent back", () => {
    const r = of(repair), back = new Date("2026-12-26T16:01:38.101+05:30").valueOf() - timeOf(r).from;
    expect(sceneAt(r, back + 120)).toMatchObject({ core: "checks", stage: "checks" });
    expect(sceneAt(r, back + 120).check?.found).toEqual(["240"]);
  });
});

describe("a run that goes on", () => {
  const live = () => {
    const s = of(agent);
    Object.assign(s.run, { over: false, status: "running", state: "Working", finished_at: null });
    s.made_by = null;
    s.answer_refs = [];
    s.work = s.work.slice(0, 9);
    s.work.push(turn({ id: "turn:3:do:0", parent: "turn:3", state: "now", uses: "data.prices", title: "Price history" }), turn({ id: "turn:3:do:1", parent: "turn:3", state: "next", uses: "risk.true_cost", title: "True cost of a trade" }));
    return s;
  };
  it("shows what is at work and what was chosen next", () => {
    const now = sceneNow(live());
    expect(now).toMatchObject({ core: "reaches", stage: "work", over: false });
    expect([...now.going]).toEqual(["turn:3:do:0"]);
    expect([...now.next]).toEqual(["turn:3:do:1"]);
  });
  it("waits for the yes of the person", () => {
    const s = live();
    s.run.status = "paused";
    s.yours = [{ id: "a", says: "Save it?", state: "waiting", asked_at: "2026-12-26T04:58:40+05:30", decided_at: null, turn: null }];
    expect(sceneNow(s)).toMatchObject({ core: "waits", stage: "yours" });
  });
  it("rests while it waits for something else", () => {
    const s = live();
    s.run.status = "paused";
    s.work = s.work.slice(0, 9);
    expect(sceneNow(s).core).toBe("rests");
  });
  it("is not thinking before a model was asked", () => {
    const s = live();
    s.work = [];
    s.run.status = "queued";
    expect(sceneNow(s)).toMatchObject({ core: "rests", stage: "context" });
  });
});

it("names a figure of a table by the table alone", () => {
  expect(nameOf("First .. rows of “Usual marks” (Limit, State, Known part)")).toBe("Usual marks");
  expect(nameOf("Largest holding")).toBe("Largest holding");
  expect(nameOf("The result in one sentence")).toBe("");
});

describe("the six stages in words", () => {
  const facts = (s: Story) => Object.fromEntries(stagesOf(s, sceneAt(s, timeOf(s).long)).map((x) => [x.id, `${x.state}: ${x.fact}`]));
  it("counts for an agent", () => expect(facts(of(agent))).toEqual({
    context: "past: 4 services offered", plan: "none: Step by step", work: "past: 9 thoughts, 4 services", checks: "past: 14 figures proven",
    yours: "none: Nothing to decide", answer: "past: Ready, with a gap",
  }));
  it("shows no plan and no yes for a single service that had neither", () => {
    expect(Object.keys(facts(of(health)))).toEqual(["context", "work", "checks", "answer"]);
    expect(Object.keys(facts(of(order)))).toContain("yours");
  });
  it("tells of a repair", () => expect(facts(of(repair)).checks).toBe("past: 8 proven, 1 put right"));
  it("claims no proof for what code worked out", () => expect(facts(of(health))).toMatchObject({ context: "past: What you own", work: "past: 3 steps by code", checks: "past: 1 passed" }));
  it("says what you said", () => expect(facts(of(order)).yours).toBe("past: You said yes"));
  it("does not call a missing answer ready", () => expect(facts(of(failed))).toMatchObject({ answer: "failed: No answer", checks: "none: Nothing to check" }));
  it("counts only what has happened until then", () => {
    const s = of(agent);
    expect(stagesOf(s, sceneAt(s, 15_000)).map((x) => `${x.id} ${x.state}`)).toEqual(["context past", "plan none", "work now", "checks ahead", "yours ahead", "answer ahead"]);
    expect(stagesOf(s, sceneAt(s, 15_000))[2]!.fact).toBe("3 thoughts, 1 service");
  });
});

it("leads from a figure to its service and its source", () => {
  const s = of(agent), figure = s.answer_refs.find((r) => r.label === "All charges")!;
  expect(traceOf(s, figure)).toEqual({ turns: ["turn:5:do:0"], places: ["service:risk.true_cost", "source:Finbuzz's rule book", "source:Yahoo Finance"] });
  expect(traceOf(s, s.answer_refs[0]!)).toEqual({ turns: [], places: [] });
});
