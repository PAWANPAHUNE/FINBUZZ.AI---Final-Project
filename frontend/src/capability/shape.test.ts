import { readFileSync } from "node:fs";
import { describe, expect, test } from "vitest";
import type { Answer, Run } from "../api/types";
import { answerOf } from "../lib/answer";
import { drawingOf, firstOf, headOf, lower } from "./shape";

const saved = (name: string) => answerOf(JSON.parse(readFileSync(`src/capability/samples/${name}.json`, "utf8")) as Run)!;
const made = (more: Partial<Answer>): Answer => ({ headline: "", facts: [], tables: [], charts: [], notes: [], files: [], data: {}, status: "ok", reason_code: "", output_class: "calculation", as_of: null, market: "IN", sources: [], ...more });
const fact = (label: string, value: string | number | null, unit = "") => ({ label, value, unit, how: "" });
const table = (columns: string[], rows: (string | number | null)[][], units = columns.map(() => "")) => ({ title: "T", columns, rows, units, told: false });

describe("the figure of an answer", () => {
  test("is the one that its first sentence speaks of, with its unit", () => {
    const head = headOf(made({ headline: "The payment is ₹43,391.16 a month. It ends in 2046.", facts: [fact("Months", 240), fact("Payment", 43391.16, "INR")] }));
    expect(head).toEqual({ verdict: "The payment is ₹43,391.16 a month.", figure: "₹43,391.16", under: "payment" });
  });
  test("a part of another number is not that figure", () => {
    expect(headOf(made({ headline: "It costs ₹1,234.50.", facts: [fact("Shares", 234), fact("Cost", 1234.5, "INR")] })).figure).toBe("₹1,234.50");
  });
  test("a loss is told as one, and a size is not", () => {
    expect(headOf(made({ headline: "", facts: [fact("Change", -4.2, "%")] })).tone).toBe("loss");
    expect(headOf(made({ headline: "", facts: [fact("Most loss", 12350, "INR")] })).tone).toBeUndefined();
  });
  test("a word for programs becomes one for people, and an unknown figure is never shown", () => {
    expect(headOf(made({ facts: [fact("Value", null, "INR"), fact("State", "COOL_DOWN")] })).figure).toBe("Cool down");
    expect(headOf(made({ facts: [fact("Value", null, "INR")] })).figure).toBeUndefined();
  });
});

describe("the picture of an answer", () => {
  test("a chart goes before a table", () => expect(drawingOf(saved("partial-with-chart")).kind).toBe("chart"));
  test("figures by name are rods from the line of nothing", () => {
    const drawn = drawingOf(made({ tables: [table(["Year", "Result"], [["2024", -50], ["2025", 150]], ["", "INR"])] }));
    if (drawn.kind !== "rods") throw new Error(drawn.kind);
    expect(drawn.zero).toBe(25);
    expect(drawn.rods.map((r) => [r.from, r.to, r.way, r.label])).toEqual([[0, 25, -1, "−₹50"], [25, 100, 1, "₹150"]]);
  });
  test("a row whose figure is not known is no rod of nothing", () => {
    const drawn = drawingOf(made({ tables: [table(["Name", "Value"], [["A", 5], ["B", null], ["C", 7]], ["", "INR"])] }));
    expect(drawn.kind === "rods" && drawn.rods.length).toBe(2);
  });
  test("words are a list, and what does not fit is counted", () => {
    const drawn = drawingOf(made({ tables: [table(["Id", "Name", "State"], Array.from({ length: 9 }, (_, n) => [`0000000${n}-0000`, `Thing ${n}`, "ok"]))] }));
    if (drawn.kind !== "names") throw new Error(drawn.kind);
    expect(drawn.rows[0]).toEqual({ name: "Thing 0", says: [], state: "ok" });
    expect(drawn.more).toBe(3);
  });
  test("without a table the other figures stand there, and never the same one twice", () => {
    const drawn = drawingOf(made({ headline: "You pay ₹10.", facts: [fact("Pay", 10, "INR"), fact("Left", 5, "INR")] }));
    expect(drawn.kind === "facts" && drawn.facts.map((f) => f.label)).toEqual(["Left"]);
  });
  test("every kept answer has a picture", () => {
    for (const name of ["breadth", "charges", "tax", "options", "portfolio-health", "position-size", "long-list", "research-notes"]) expect([name, drawingOf(saved(name)).kind]).not.toEqual([name, "none"]);
  });
});

test("the first sentence ends where the next one begins, not at a decimal point", () => {
  expect(firstOf("NIFTY50 closed at 24,190.50 on 24 Dec. It rose.")).toBe("NIFTY50 closed at 24,190.50 on 24 Dec.");
  expect(lower("PPF rate")).toBe("PPF rate");
  expect(lower("Most loss")).toBe("most loss");
});
