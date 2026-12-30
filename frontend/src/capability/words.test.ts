import { expect, test } from "vitest";
import { dated, forSheet, isChange, isNumeric, plainCode, whatItIs } from "./words";

test("only a name that says so makes a change", () => {
  for (const name of ["Gain on paper", "Change", "It changes by", "Result", "1 week", "Short-term gains", "Share moved", "Move of all spans"]) expect(isChange(name), name).toBe(true);
  for (const name of ["Chance of a gain", "Loss at the stop", "Moves in a year by", "Value", "Most loss", "Worst case", "Share of the risk", "Changed"]) expect(isChange(name), name).toBe(false);
});

test("a column with one word in it is no column of figures", () => {
  expect(isNumeric({ rows: [["1"], [null], [2]] }, 0)).toBe(true);
  expect(isNumeric({ rows: [["84000.0"], ["no limit"]] }, 0)).toBe(false);
  expect(isNumeric({ rows: [[null]] }, 0)).toBe(false);
});

test("a spreadsheet gets the digits that are shown", () => {
  expect(forSheet("559.515630845005", "INR")).toBe("559.52");
  expect(forSheet(-1204.15, "INR")).toBe("-1204.15");
  expect(forSheet(167854.69, "INR")).toBe("167854.69");
  expect(forSheet(6.06, "%")).toBe("6.06");
  expect(forSheet(1234, "")).toBe("1234");
  expect(forSheet(null, "INR")).toBe("");
  expect(forSheet("2026-12-24", "")).toBe("24 Dec 2026");
  expect(forSheet("=HYPERLINK(1)", "")).toBe("'=HYPERLINK(1)");
  expect(forSheet("a\tb\nc", "")).toBe("a b c");
});

test("a day kept as midnight has no hour", () => {
  expect(dated("2026-12-24T00:00:00Z")).toBe("24 Dec 2026");
  expect(dated("2026-12-25T20:14:55.899286Z")).toBe("26 Dec 2026, 01:44");
  expect(plainCode("charges_missing")).toBe("Charges missing");
});

test("a copied figure never takes a digit from its unit, and a code stays a code", () => {
  expect([forSheet(72, "of 100"), forSheet(41.5, "of 100"), forSheet("-1234.5", "INR"), forSheet(5, "USD"), forSheet(-2.5, "%")]).toEqual(["72", "41.50", "-1234.50", "5.00", "-2.50"]);
  expect([forSheet("0.0045", ""), forSheet("00012345", ""), forSheet("1234e567", ""), forSheet("=1+1", "")]).toEqual(["0.0045", "00012345", "1234e567", "'=1+1"]);
});

test("what is needed is a size and not a change", () => {
  expect(["Gain needed after the worst fall", "Move needed", "Gain on paper", "Move"].map(isChange)).toEqual([false, false, true, true]);
});

test("rules that a model read out of words are not called the work of code alone", () => {
  expect(whatItIs({ output_class: "calculation", data: {} })).toBe("Worked out by code, not by a model");
  expect(whatItIs({ output_class: "calculation", data: { made_how: "Your words, read by a model and checked by code" } })).toBe("Your words, read by a model and checked by code");
});
