import { describe, expect, it } from "vitest";
import type { AnswerRef } from "../run/harness";
import { filled, shortOf } from "./missions";
import { verdictOf } from "./verdict";

const at = (text: string, figure: string): AnswerRef => ({ where: "text", start: text.indexOf(figure), end: text.indexOf(figure) + figure.length, text: figure, proof: "service", turns: [], label: null, how: null });

describe("the line over the picture", () => {
  it("is the line of the main figure, as it was written, without its marks", () => {
    const text = "**Result (100 INFY)**\n\nBuy at ₹1,083.50 [r3].\n\n- All charges, buy and sell: ₹255.90 [r5, r5b]\n- Gain: ₹10,835";
    expect(verdictOf(text, at(text, "₹255.90"))).toBe("All charges, buy and sell: ₹255.90");
  });
  it("reads a row of a table and a bold line", () => {
    const text = "| Charges | ₹255.90 |\n**Monthly payment: ₹43,391.16** [r2]";
    expect(verdictOf(text, at(text, "₹255.90"))).toBe("Charges: ₹255.90");
    expect(verdictOf(text, at(text, "₹43,391.16"))).toBe("Monthly payment: ₹43,391.16");
  });
  it("keeps the sign of a figure that begins the line", () => {
    const text = "-₹8,904.17 is the loss";
    expect(verdictOf(text, at(text, "-₹8,904.17"))).toBe(text);
    expect(verdictOf(`- ${text}`, at(`- ${text}`, "-₹8,904.17"))).toBe(text);
  });
  it("takes one sentence out of a long line, and never cuts inside one", () => {
    const long = "The market opened calmly and nothing in the news of this week changed the picture of the shares you own. Your worst day would cost ₹5,383. More follows in the parts below, each with its own source and its own day.";
    expect(verdictOf(long, at(long, "₹5,383"))).toBe("Your worst day would cost ₹5,383.");
  });
  it("skips headings when no figure is known", () => {
    expect(verdictOf("# Answer\n\n**What I found**\nNothing speaks against it.", null)).toBe("Nothing speaks against it.");
    expect(verdictOf("**Delivery costs ₹56.10, intraday ₹33.42.** [r2] [r2b]\n\n- More", null)).toBe("Delivery costs ₹56.10, intraday ₹33.42.");
    expect(verdictOf("", null)).toBe("");
  });
});

it("shortens the name of a job for a list and fills its places", () => {
  expect(shortOf("The health of my portfolio, and the three things that could hurt it")).toBe("The health of my portfolio");
  expect(shortOf("Put ₹2,00,000 to work inside my limits, with charges and tax")).toBe("Put ₹2,00,000 to work inside my limits");
  expect(shortOf("Is my rule better than luck?")).toBe("Is my rule better than luck?");
  expect(filled("On {share}, not {other}", { share: "INFY" })).toBe("On INFY, not {other}");
});
