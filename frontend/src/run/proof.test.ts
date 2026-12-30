import { expect, test } from "vitest";
import { recorded } from "./recorded";
import { bare, cut, proofOf } from "./proof";
import type { Kept } from "./story";
import { storyOf } from "./story";

const run = recorded("compare").last;
const text = (run.result!.payload as { text: string }).text;
const proof = proofOf(storyOf(run), run.title, text);
/** The facts as the engine saved them, read here without the code under test. */
const raw = (ref: string) => run.steps.flatMap((s) => (s.response as { results?: Kept[] }).results ?? []).find((r) => r.ref === ref)!.answer.facts.map((f) => f.value);

test("the same amount in another writing is the same; a share of it is not", () => {
  expect(["₹1,50,000.00", "150000", "5%", "5", "\u22121,204.5", "+3"].map(bare)).toEqual(["150000", "150000", "5%", "5", "-1204.5", "3"]);
});

test("every figure of the recorded answer leads to a step that really shows it", () => {
  const pieces = cut(text, proof);
  const linked = pieces.filter((p) => typeof p === "object" && "figure" in p) as { figure: string; ref: string }[];
  // ₹10,000 stands in all three results. The model took it from r3.
  expect(linked.map((l) => [l.figure, l.ref])).toEqual([["₹348.23", "r2"], ["₹56.10", "r2b"], ["₹9,651.77", "r2"], ["₹10,000", "r3"], ["₹3,120", "r3"]]);
  for (const { figure, ref } of linked) expect(raw(ref)).toContain(Number(figure.replace(/[₹,]/g, "")));
  expect(pieces.filter((p) => typeof p === "object" && "mark" in p).length).toBeGreaterThan(1);
  // Nothing of the text is lost.
  expect(pieces.map((p) => (typeof p === "string" ? p : "figure" in p ? p.figure : "mark" in p ? p.mark : "")).join("")).toBe(text);
});

const made = (figures: Record<string, string[]>, own: string[] = []) => ({
  figures: new Map(Object.entries(figures).map(([k, v]) => [k, new Set(v)])), own: new Set(own), known: new Map(), taken: new Map<string, Set<string>>(),
  titles: new Map(Object.values(figures).flat().map((r) => [r, r])),
});

test("in doubt there is no link", () => {
  const two = made({ "500": ["r1", "r2"], "12": ["r1"], "1500": ["r1"], "7%": ["r3"] }, ["1500"]);
  // Two results show it and nothing says which.
  expect(cut("It is ₹500.", two)).toEqual(["It is ₹500."]);
  // The mark beside it says which.
  expect(cut("It is ₹500 [r2].", two)).toEqual(["It is ", { figure: "₹500", ref: "r2" }, " [", { mark: "r2" }, "]."]);
  // A mark behind another figure or another sentence says nothing about this one.
  expect(cut("It is ₹500, not ₹700 [r2]", two)[0]).toBe("It is ₹500, not ₹700 [");
  expect(cut("It is ₹500. That is much [r2]", two)[0]).toBe("It is ₹500. That is much [");
  // The place the model took it from says which.
  expect(cut("It is ₹500.", { ...two, taken: new Map([["500", new Set(["r1"])]]) })).toEqual(["It is ", { figure: "₹500", ref: "r1" }, "."]);
  // A small bare number, the person's own figure, a part of a longer number and of a word.
  expect(cut("12 months at ₹1,500, Q500, 1.500, 500-day", two)).toEqual(["12 months at ₹1,500, Q500, 1.500, 500-day"]);
  // 7 is not 7%. A mark that names no step stays text.
  expect(cut("₹7 and 7% [r9]", two)).toEqual(["₹7 and ", { figure: "7%", ref: "r3" }, " [r9]"]);
  expect(cut("[r1, r2]", two)).toEqual(["[", { mark: "r1" }, ", ", { mark: "r2" }, "]"]);
});

test("a figure that was taken out is not hidden", () => {
  expect(cut("It costs [number without proof removed] now", made({}))).toEqual(["It costs ", { removed: true }, " now"]);
});

test("a figure that the model also wrote by hand is not said to come from its place", () => {
  expect(proof.taken.get("10000")).toEqual(new Set(["r3"]));
  expect(proofOf(storyOf(run), run.title, `${text} And ₹10,000 again.`).taken.has("10000")).toBe(false);
});

test("a sum of a partial figure is partial, and reads with the figure", () => {
  const { last } = recorded("plain"), sum = last.steps.find((s) => s.name === "calculate")!;
  const steps = [...run.steps, { ...sum, id: 9001, key: "turn:9:do:0", request: { ...sum.request, arguments: JSON.stringify({ expression: "{{r2.2}} * 2" }) }, response: { told: { ref: "r9", value: "696.46" } } }];
  const lines = storyOf({ ...run, steps });
  expect(lines.find((l) => l.ref === "r9")!.what).toBe("Worked out ₹348.23 * 2");
  expect(proofOf(lines, "", "").known.get("r9")).toBe("partial");
});
