import { describe, expect, it } from "vitest";
import type { Answer } from "../../api/types";
import india from "../samples/tax__tax.india.json";
import compare from "../samples/tax__income.compare.json";
import { readTax } from "./read";

const answer = (s: { result: { payload: unknown } }) => s.result.payload as Answer;

describe("the tax bill", () => {
  it("adds up line by line with the answer's own figures", () => {
    const v = readTax(answer(india));
    if (v.kind !== "bill") throw new Error(v.kind);
    expect(v.verdict).toBe("Nothing to pay: your long-term gain is inside the free amount.");
    expect(v.totalText).toBe("₹0");
    expect(v.steps.map((s) => [s.label, s.text])).toEqual([
      ["Long-term gain", "+₹12,000"],
      ["Short-term loss", "\u2212₹4,000"],
      ["Free amount", "\u2212₹8,000"],
    ]);
    expect(v.steps.map((s) => [s.from, s.to])).toEqual([[0, 12000], [12000, 8000], [8000, 0]]);
    expect(v.free).toEqual({ part: 8000 / 125000, usedText: "₹8,000", mostText: "₹1,25,000" });
  });

  it("puts each sold lot on the time line with the answer's dates, and no date of its own", () => {
    const v = readTax(answer(india));
    if (v.kind !== "bill") throw new Error(v.kind);
    expect(v.lots.map((l) => [l.symbol, l.fromText, l.toText, l.long, l.rateText])).toEqual([
      ["INFY", "1 Jun 2023", "1 Aug 2025", true, "12.50%"],
      ["TCS", "2 May 2025", "1 Sep 2025", false, "20%"],
    ]);
    expect(v.months).toBe(12);
  });

  it("compares three ways to save", () => {
    const v = readTax(answer(compare));
    if (v.kind !== "compare") throw new Error(v.kind);
    expect(v.verdict).toBe("Debt fund leaves the most after tax, if the rates hold.");
    expect(v.ways.map((w) => [w.name, w.beforeText, w.afterText, w.moneyText, w.best])).toEqual([
      ["Deposit", "7.19%", "4.94%", "₹1,27,271", false],
      ["Bond", "6.93%", "4.65%", "₹1,25,485", false],
      ["Debt fund", "7%", "5.01%", "₹1,27,678", true],
    ]);
  });

  it("shows the day from which a sale that is not made yet is taxed less", () => {
    const sale = {
      facts: [
        { label: "Bought on", value: "2026-03-10", unit: "", how: "" },
        { label: "Tax with cess", value: 2080, unit: "INR", how: "" },
        { label: "Taxed less from", value: "2027-03-11", unit: "", how: "it is long-term then" },
        { label: "Less tax then", value: 2080, unit: "INR", how: "" },
      ],
      tables: [{ title: "From the sale to what is left", columns: ["Step", "Amount"], units: ["", "INR"], told: false,
        rows: [["Sale", 60000], ["Paid when you bought", -50000], ["Income tax with cess", -2080], ["Left", 7920]] }],
      data: {}, notes: [], headline: "",
    } as unknown as Answer;
    const v = readTax(sale);
    if (v.kind !== "sale") throw new Error(v.kind);
    expect(v.later).toMatchObject({ fromText: "11 Mar 2027", lessText: "₹2,080" });
    expect(v.verdict).toBe("From 11 Mar 2027 the same sale is taxed less.");
    expect(v.partText).toBe("");
    expect(readTax({ ...sale, status: "partial" })).toMatchObject({ partText: "Not complete: the tax may be different." });
    expect(v.steps.at(-1)).toMatchObject({ label: "Left", text: "₹7,920", from: 0, to: 7920 });
  });

  it("adds the tax that a loss saves, and does not take it off", () => {
    const loss = {
      facts: [{ label: "Bought on", value: "2026-03-10", unit: "", how: "" }, { label: "Tax with cess", value: -4160, unit: "INR", how: "" }],
      tables: [{ title: "From the sale to what is left", columns: ["Step", "Amount"], units: ["", "INR"], told: false,
        rows: [["Sale", 30000], ["Paid when you bought", -50000], ["Income tax with cess", 4160], ["Left", -15840]] }],
      data: {}, notes: [], headline: "",
    } as unknown as Answer;
    const v = readTax(loss);
    if (v.kind !== "sale") throw new Error(v.kind);
    expect(v.steps.map((s) => s.text)).toEqual(["\u20b930,000", "\u2212\u20b950,000", "+\u20b94,160", "\u2212\u20b915,840"]);
    expect(v.steps[2]).toMatchObject({ from: -20000, to: -15840, tone: "gain" });
  });

  it("keeps an unknown total and unknown lines as not known", () => {
    const base = answer(india);
    const facts = base.facts.map((f) => (f.label === "Tax in all" || f.label === "Cess" ? { ...f, value: null } : f));
    const v = readTax({ ...base, facts, status: "partial" });
    if (v.kind !== "bill") throw new Error(v.kind);
    expect(v.verdict).toBe("The whole tax could not be worked out yet.");
    expect(v.totalText).toBe("not known");
    expect(v.steps.find((s) => s.label === "Cess")).toMatchObject({ text: "not known" });
    expect(v.partText).toBe("Not complete: the tax may be different.");
  });

  it("says in sight when part of the sales are left out", () => {
    const base = answer(india);
    const v = readTax({ ...base, status: "partial", tables: [...base.tables, { title: "No result for these", columns: ["Symbol", "Why"], rows: [["ABC", "x"]], units: ["", ""], told: false }] });
    if (v.kind !== "bill") throw new Error(v.kind);
    expect(v.partText).toBe("Some sales could not be counted. The tax may be different.");
    expect(v.verdict).toBe("Nothing to pay on what could be counted.");
  });

  it("compares before tax when the tax rate is not known, never as nothing left", () => {
    const base = answer(compare);
    const [table] = base.tables;
    const unknown = {
      ...table!,
      columns: table!.columns.map((c) => (c === "Money after tax on that day" ? "Money before tax on that day" : c)),
      rows: table!.rows.map((r) => r.map((cell, i) => (i === 2 ? null : cell))),
    };
    const v = readTax({ ...base, status: "partial", tables: [unknown] });
    if (v.kind !== "compare") throw new Error(v.kind);
    expect(v.verdict).toMatch(/earns the most before tax; your tax is not known\.$/);
    expect(v.moneyText).not.toBe("not known");
    expect(v.ways.every((w) => w.after === null && w.afterText === "not known")).toBe(true);
    expect(v.ways.filter((w) => w.best)).toHaveLength(1);
  });

  it("says in sight when a comparison is partial", () => {
    const v = readTax({ ...answer(compare), status: "partial" });
    expect(v).toMatchObject({ kind: "compare", partText: "Not complete: the tax may be different." });
  });

  it("draws nothing when there are no figures", () => {
    expect(readTax({ headline: "x" } as Answer).kind).toBe("none");
  });
});
