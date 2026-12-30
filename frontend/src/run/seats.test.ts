import { expect, it } from "vitest";
import type { Story } from "./harness";
import agent from "./samples/stories/agent.json";
import { placesOf, type Place } from "./scene";
import { asleepOf, seated, seatsOf } from "./seats";

const over = agent as unknown as Story, live: Story = { ...over, run: { ...over.run, over: false, status: "running", finished_at: null }, work: over.work.slice(0, 1) };
const some = (from: number, n: number): Place[] => Array.from({ length: n }, (_, k) => ({ id: `service:${from + k}`, kind: "service", name: `S${from + k}` }));
const ids = (all: Place[]) => all.map((p) => p.id);

it("lets those stand there who may work, and nobody once it is over", () => {
  expect(asleepOf(live).map((p) => p.name)).toEqual(over.context.offered!.filter((o) => o.kind === "service").map((o) => o.title));
  expect(asleepOf({ ...live, work: [], context: { ...live.context, offered: null } }, [{ id: "tax.india", title: "Tax" }]).map((p) => p.name)).toEqual(["All services", "Tax"]);
  expect(asleepOf(over)).toEqual([]);
});

it("does not let a service sleep that was used", () => {
  const used = { ...live, context: { ...live.context, offered: over.work.filter((t) => t.uses).map((t) => ({ id: t.uses!, title: t.title, kind: "service", why: null })) }, work: over.work };
  expect(asleepOf(used)).toEqual([]);
});

it("names a part of the plan before it begins, and keeps its seat when it does", () => {
  const part = { id: "tax", part: "The tax", who: { id: "tax-reader", name: "Tax reader" }, state: "next" as const, turn: null, after: [], asks_you: false };
  const before = seatsOf([], [], asleepOf({ ...live, plan: [part] }));
  expect(before[0]).toMatchObject({ id: "agent:tax", name: "Tax reader" });
  const helper = { ...over.work[0]!, id: "h1", kind: "helper" as const, parent: null, state: "now" as const };
  const begun = { ...live, plan: [{ ...part, state: "now" as const, turn: "h1" }], work: [...live.work, helper] };
  expect(seatsOf(before, placesOf(begun), asleepOf(begun))[0]!.id).toBe("agent:tax");
});

it("closes the gaps when the run is over", () => {
  const during = seated([], live), after = seated(during, over);
  expect(during.length).toBeGreaterThan(placesOf(live).length);
  expect(ids(after).sort()).toEqual(ids(placesOf(over)).sort());
});

it("wakes a service where it stands, and moves nobody", () => {
  const before = seatsOf([], some(0, 1), some(1, 3)), after = seatsOf(before, [...some(0, 1), ...some(3, 1), ...some(9, 1)], some(1, 2));
  expect(ids(before)).toEqual(["service:0", "service:1", "service:2", "service:3"]);
  expect(ids(after)).toEqual(["service:0", "service:1", "service:2", "service:3", "service:9"]);
});

it("gives a newcomer the seat of one that sleeps when the rows are full, never that of one at work", () => {
  const before = seatsOf([], some(0, 3), some(3, 4));
  expect(before).toHaveLength(6);
  const after = seatsOf(before, [...some(0, 3), ...some(20, 4)], some(3, 4));
  expect(ids(after).slice(0, 3)).toEqual(ids(before).slice(0, 3));
  expect(ids(after)).toEqual(expect.arrayContaining(ids(some(20, 4))));
});
