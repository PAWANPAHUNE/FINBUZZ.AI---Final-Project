import { describe, expect, it } from "vitest";
import { figureIn, frameOf } from "./count";

describe("figureIn", () => {
  it("knows a figure that stands alone", () => {
    for (const text of ["₹3,54,502", "+₹1,455.20", "−₹81,600", "10.46%", "65 of 100", "₹540.0 crore", "14", "+17%", "$1,234,567.00"]) expect(figureIn(text), text).not.toBeNull();
  });

  it("leaves words, days, years and nothing alone", () => {
    for (const text of ["24 Dec 2026", "2026", "Buy at most 63 shares; your risk sets that.", "06:42", "not known", "", "₹0", "A1"]) expect(figureIn(text), text).toBeNull();
  });
});

describe("frameOf", () => {
  const part = (text: string, at: number) => frameOf(figureIn(text)!, at);

  it("begins at nothing and ends as the figure is written", () => {
    expect(part("₹3,54,502", 0)).toBe("₹0");
    expect(part("+₹1,455.20", 0)).toBe("+₹0.00");
    for (const text of ["₹3,54,502", "+₹1,455.20", "65 of 100", "₹540.0 crore"]) expect(part(text, 1)).toBe(text);
  });

  it("groups on its way as the figure does", () => {
    expect(part("₹3,54,502", 0.5)).toMatch(/^₹\d,\d\d,\d{3}$/);
    expect(part("$1,234,567", 0.5)).toMatch(/^\$\d{1,3}(,\d{3}){2}$/);
    expect(part("65 of 100", 0.5)).toMatch(/^\d\d of 100$/);
  });
});
