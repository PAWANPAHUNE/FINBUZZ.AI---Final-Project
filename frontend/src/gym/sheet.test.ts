import { expect, it } from "vitest";
import { sheetOf } from "./sheet";

const TEXT = `**Result (100 INFY)**

Buy at ₹1,083.50 (last close) [r3].

**Sell 10% higher, at 1,191.85** [r4]
- All charges: ₹255.90
- Gain after charges, before tax: ₹10,579.10
**Stop 8% lower, at 996.82**
- Loss including charges: -₹8,904.17 [r5b]

**Missing: the amount left after tax**
The rule book returned no rate.

**Assumptions**
- You buy at the last closing price: every figure moves with it.
- Dividends are not counted.`;
const words = (t: string) => t.replace(/[-*•\s:]+/g, " ").trim();

it("puts names and figures into rows, with what is won and lost", () => {
  const { figures } = sheetOf(TEXT), rows = figures.flatMap((p) => ("rows" in p ? p.rows : []));
  expect(rows.map((r) => [r.value, r.is])).toEqual([["₹255.90", ""], ["₹10,579.10", "gain"], ["-₹8,904.17 [r5b]", "loss"]]);
});
it("leaves words as words and sets them beside, in their order", () => {
  const { beside } = sheetOf(TEXT);
  expect(beside).toHaveLength(1);
  expect("text" in beside[0]! && beside[0].text).toMatch(/^\*\*Missing[\s\S]*Assumptions[\s\S]*Dividends/);
});
it("loses and adds no word", () => {
  const { figures, beside } = sheetOf(TEXT);
  expect(words([...figures, ...beside].map((p) => ("text" in p ? p.text : p.rows.map((r) => `${r.name}: ${r.value}`).join("\n"))).join("\n"))).toBe(words(TEXT));
});
it("is only words when nothing is counted", () => {
  expect(sheetOf("Nothing was found. Try again.").figures).toEqual([]);
});
