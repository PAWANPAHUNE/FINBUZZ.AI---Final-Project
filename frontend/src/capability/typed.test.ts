import { describe, expect, test } from "vitest";
import type { Field } from "../api/types";
import { grouped, pasted, regrouped, rowsOf, rowsText, typedFrom, ungrouped } from "./typed";

const column = (name: string, widget: Field["widget"] = "text") => ({ name, label: name[0]!.toUpperCase() + name.slice(1).replace("_", " "), widget, path: `h.${name}` }) as Field;
const HOLDING = [column("symbol"), column("name"), column("quantity", "number"), column("average_cost", "number"), column("price", "number")];

const type = (keys: string, western = false) => [...keys].reduce((box, key) => regrouped(box, box + key, western), "");

describe("figures while they are typed", () => {
  test("are grouped as in India, or in thousands", () => {
    expect(type("1500000")).toBe("15,00,000");
    expect(type("1500000.50")).toBe("15,00,000.50");
    expect(type("1500000", true)).toBe("1,500,000");
    expect(type("-12500")).toBe("-12,500");
    expect(type("2026")).toBe("2026");
    expect(type("999")).toBe("999");
  });
  test("a comma of the person is never moved or lost", () => {
    expect(type("1,5")).toBe("1,5");
    expect(ungrouped("1,5")).toBe("1,5");
    expect(type("5,00")).toBe("5,00");
    expect(ungrouped("5,00")).toBe("5,00");
    expect(ungrouped("abc")).toBe("abc");
  });
  test("the plain number is sent", () => {
    for (const whole of ["1500000", "-12500", "0.5", "2026", "1560", "100000.25"]) {
      expect(ungrouped(grouped(whole))).toBe(whole);
      expect(ungrouped(grouped(whole, true))).toBe(whole);
    }
  });
  test("taking a digit away groups anew", () => {
    expect(regrouped("15,00,000", "15,00,00")).toBe("1,50,000");
  });
});

describe("a paste", () => {
  test("from a spreadsheet, without heads, fills from the cell on", () => {
    expect(pasted("10\t1400\n20\t1,500\n", HOLDING, 2)).toMatchObject({ rows: [["", "", "10", "1400", ""], ["", "", "20", "1,500", ""]], left: [], headed: false });
  });
  test("with a broker's heads, and says what it did not take", () => {
    expect(pasted("Instrument\tQty.\tAvg. cost\tLTP\tP&L\nINFY\t10\t1400\t1500\t1000", HOLDING)).toMatchObject({ rows: [["INFY", "", "10", "1400", "1500"]], left: ["P&L"], headed: true });
  });
  test("a file with commas, with a comma inside quotes", () => {
    expect(pasted('symbol,quantity,average cost\nINFY,10,"1,400"\nTCS,5,3000', HOLDING)?.rows).toEqual([["INFY", "", "10", "1,400", ""], ["TCS", "", "5", "3000", ""]]);
  });
  test("commas without heads are not taken apart: 1,500 may be one number", () => {
    expect(pasted("INFY,1,500\nTCS,2,500", HOLDING)?.rows[0]).toEqual(["INFY,1,500", "", "", "", ""]);
  });
  test("one plain text is left to the browser", () => {
    expect(pasted("INFY", HOLDING)).toBeNull();
    expect(pasted("1,500", HOLDING)).toBeNull();
  });
  test("cells that do not fit are named", () => {
    expect(pasted("5\t6\t7", HOLDING, 3)?.left).toEqual(["7"]);
  });
});

test("rows go to the server and come back the same, with empty cells at both ends", () => {
  const rows = [["", "Infosys", "10", "1,400", ""], ["TCS", "", "5", "", ""]];
  const text = rowsText([...rows, ["", " ", "", "", ""]], HOLDING);
  expect(text.split("\n")[0]).toBe("| Symbol | Name | Quantity | Average cost | Price |");
  expect(rowsOf(text, HOLDING)).toEqual(rows);
  expect(rowsOf("Symbol | Quantity\nINFY | 10", HOLDING)).toEqual([["INFY", "", "10", "", ""]]);
  expect(rowsText([["", ""]], HOLDING)).toBe("");
});

describe("what a fresh reader proved wrong", () => {
  const column = (name: string, label: string, widget = "number") => ({ name, label, path: name, widget }) as never;
  const columns = [column("symbol", "Symbol", "text"), column("name", "Name", "text"), column("isin", "Isin", "text"), column("quantity", "Quantity"), column("average_cost", "Average cost")];
  test("a head with a digit is still a head", () => {
    const got = pasted("Symbol\tQty\tAvg cost\tLTP\t52W High\nINFY\t10\t1400\t1500\t1900", columns)!;
    expect(got).toMatchObject({ headed: true, rows: [["INFY", "", "", "10", "1400"]], left: ["LTP", "52W High"] });
  });
  test("two heads for one column: the first counts", () => {
    expect(pasted("Symbol\tQty\tQuantity\nINFY\t10\t99", columns)).toMatchObject({ headed: true, rows: [["INFY", "", "", "10", ""]], left: ["Quantity"] });
  });
  test("a comma that was pasted over a figure stays where it was", () => {
    expect(regrouped("8,00,000", "12,50", false, true)).toBe("12,50");
    expect(regrouped("8,00,000", "8,5", false, true)).toBe("8,5");
    expect(regrouped("8,00,000", "8,00,0005", false, true)).toBe("80,00,005");
    expect(regrouped("8,00,000", "5", false, true)).toBe("5");
  });
});

describe("lines of a saved run", () => {
  const box = (example: string): Field => ({ name: "goals", path: "goals", label: "Goals", widget: "long", example } as unknown as Field);
  const schema = {
    properties: { goals: { items: { $ref: "#/$defs/Goal" } } },
    $defs: { Goal: { required: ["name", "cost"], properties: { name: {}, cost: {}, years: {}, saved: {} } } },
  };
  // The database gives the parts back in an order of its own.
  const given = { goals: [{ cost: "2500000", name: "House", saved: null, years: "6" }, { cost: "10", name: "A, B", saved: "4", years: null }] };

  test("are written as a person types them, in the order of the service", () => {
    expect(typedFrom([box("House, 2500000, 6, 400000")], given, schema).goals).toBe("House, 2500000, 6\nA, B | 10 |  | 4");
  });
  test("name what the first places of a line do not hold", () => {
    expect(typedFrom([box("House, 2500000")], given, schema).goals).toBe("House, 2500000, years: 6\nA, B | 10 | saved: 4");
  });
  test("leave plain text and plain lists as they are", () => {
    expect(typedFrom([box("")], { goals: "one, two" }, schema).goals).toBe("one, two");
    expect(typedFrom([box("")], { goals: [] }, schema).goals).toBe("");
    expect(typedFrom([box("")], { goals: ["a", "b"] }, schema).goals).toBe("a\nb");
  });
});
