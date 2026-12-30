import { expect, it } from "vitest";
import type { AnswerRef, Story } from "./harness";
import agent from "./samples/stories/agent.json";
import order from "./samples/stories/order.json";
import { gaveOf, placesOf } from "./scene";
import { aroundOf, mainOf } from "./View";

const code = order as unknown as Story;
const ref = (text: string | null, label: string | null = null, proof: AnswerRef["proof"] = "service"): AnswerRef => ({ where: "headline", start: 0, end: 1, text, proof, turns: ["service"], label, how: null });

it("never takes a day, a bare count or a mark as what the answer is about", () => {
  expect(mainOf(code, [ref("04"), ref("100"), ref("₹780"), ref("₹900", "Limit")], undefined)?.text).toBe("₹780");
  expect(mainOf(code, [ref("100"), ref("9e8c7c4e", "Number"), ref("2024-06-04", "Evening of")], undefined)).toBeNull();
  expect(mainOf(code, [ref("₹1,000", null, "you")], undefined)).toBeNull();
});
it("takes a number with its name, and a named figure that stays on that Mac", () => {
  expect(mainOf(code, [ref("7"), ref("12", "Days to sell")], undefined)?.text).toBe("12");
  expect(mainOf(code, [ref(null, "Value today")], undefined)?.label).toBe("Value today");
});
it("takes from an agent the figure it set in bold", () => {
  const s = agent as unknown as Story, one = s.answer_refs.filter((r) => ["service", "sum"].includes(r.proof) && r.label && r.label !== "Result")[1]!;
  const text = `${"x".repeat(one.start - 2)}**${"9".repeat(one.end - one.start)}**`;
  expect(mainOf(s, s.answer_refs, { result: { payload: { [one.where]: text } } } as never)).toBe(one);
});
it("never takes a word such as none, although a service gave it a name", () => {
  const s = agent as unknown as Story, one = s.answer_refs.find((r) => ["service", "sum"].includes(r.proof) && r.label && r.label !== "Result")!;
  const none = { ...one, start: 0, end: 4, label: "Groups" }, value = { ...one, start: 5, end: 9 };
  expect(mainOf(s, [none, value], { result: { payload: { [one.where]: "none ₹780" } } } as never)).toBe(value);
});

it("says what a place gave in all, and never more than was saved", () => {
  const s = agent as unknown as Story, done = new Set(s.work.filter((t) => t.at).map((t) => t.id)), of = (name: string, turns = done) => gaveOf(s, placesOf(s).find((p) => p.name === name)!, turns);
  expect(of("True cost of a trade")).toBe("12 figures");
  expect(of("Calculator")).toBe("2 figures");
  expect(of("Market rule on a day")).toBe("No result");
  expect(of("True cost of a trade", new Set())).toBe("");
});
it("says a figure without a name in the words around it, and adds none", () => {
  const headline = "Replay, evening of 04 Jun 2024: Your order to buy 100 SBIN at ₹780 or less waits.", start = headline.indexOf("₹780");
  const run = { result: { payload: { headline, short: "₹780." } } } as never;
  expect(aroundOf(run, { ...ref("₹780"), start, end: start + 4 })).toBe("… buy 100 SBIN at ₹780 or less …");
  expect(aroundOf(run, { ...ref("₹780"), where: "short", start: 0, end: 4 })).toBeNull();
  expect(aroundOf(undefined, ref("₹780"))).toBeNull();
});
