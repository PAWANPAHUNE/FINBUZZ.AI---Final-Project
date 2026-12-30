import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { MEASURES, readRule, sayRule, says, startOf } from "./measures";

const server = readFileSync("../src/finbuzz/services/screens/measures.py", "utf8");

describe("the words of a rule", () => {
  it("knows only measures that the server can work out, with the same unit", () => {
    for (const m of MEASURES) expect(server).toContain(`Measure("${m.title}", "${m.unit}"`);
  });

  it("takes a rule of the server apart and says it again", () => {
    expect(readRule("Price on profit below 25x")).toEqual({ title: "Price on profit", how: "below", value: "25", unit: "x" });
    expect(readRule("Market value, crore above 2500")).toMatchObject({ title: "Market value, crore", value: "2500", unit: "" });
    expect(sayRule(readRule("Return on equity at least 15%"))).toBe("Return on equity at least 15");
  });

  it("leaves a rule it cannot take apart as it was", () => {
    for (const line of ["Sector is not bank", "Market value, crore from 2500 to 17000"]) expect(sayRule(readRule(line))).toBe(line);
  });

  it("shows a distance by a name that does not say above or below twice", () => {
    expect(says("Above the average of 200 days")).toBe("Gap to the 200-day average");
    expect(says("Below the high of a year")).toBe("Fall from the high of a year");
    expect(says("Above the low of 50 days")).toBe("Rise from the low of 50 days");
    expect(says("Price on profit")).toBe("Price on profit");
  });

  it("begins a new rule with a usual figure", () => {
    expect(startOf("Debt on equity")).toEqual({ title: "Debt on equity", how: "below", value: "0.5", unit: "x" });
    expect(startOf("nothing")).toBeNull();
  });
});
