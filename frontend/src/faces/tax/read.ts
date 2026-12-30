import type { Answer, Value } from "../../api/types";
import { NOT_KNOWN, change, day, money, percent, rough } from "../../lib/figures";
import { fact, num, rows, text } from "../portfolio/answer";

export interface Step { label: string; text: string; from: number; to: number; tone: "gain" | "loss" | "free" | "tax" | "left" }
export interface Lot { symbol: string; from: string; to: string; fromText: string; toText: string; long: boolean; rateText: string; gainText: string }
export interface Way { name: string; before: number; after: number | null; beforeText: string; afterText: string; moneyText: string; best: boolean }

export type View =
  | { kind: "bill"; verdict: string; totalText: string; partText: string; steps: Step[]; free: { part: number; usedText: string; mostText: string } | null; lots: Lot[]; months: number | null }
  | { kind: "sale"; verdict: string; totalText: string; steps: Step[]; boughtText: string; partText: string; later: { from: string; fromText: string; lessText: string } | null; bought: string }
  | { kind: "compare"; verdict: string; moneyText: string; partText: string; known: boolean; ways: Way[] }
  | { kind: "none"; verdict: string };

const partly = (a: Answer) => (a.status === "partial" ? "Not complete: the tax may be different." : "");

const taken = (value: Value | undefined) => (num(value) ? `\u2212${money(Math.abs(num(value)!))}` : money(value));

export function readTax(answer: Answer): View {
  return readBill(answer) ?? readSale(answer) ?? readCompare(answer) ?? { kind: "none", verdict: "No tax figures came back." };
}

/** Each line starts where the one before it ended. A place on screen, never a figure. */
function walk(lines: (Omit<Step, "from" | "to"> & { by: number; fresh?: boolean })[]): Step[] {
  let at = 0;
  return lines.map(({ by, fresh, ...line }) => {
    const from = fresh ? 0 : at;
    at = from + by;
    return { ...line, from, to: at };
  });
}

function readBill(a: Answer): View | null {
  const total = fact(a, "Tax in all");
  const short = fact(a, "Short-term gains"), long = fact(a, "Long-term gains");
  if (!total || !short || !long) return null;
  const free = fact(a, "Free amount used")?.value ?? null;
  const gain = (label: string, value: Value) => ({
    label: `${label} ${(num(value) ?? 0) < 0 ? "loss" : "gain"}`, text: change(value, "INR"), by: num(value) ?? 0,
    tone: ((num(value) ?? 0) < 0 ? "loss" : "gain") as Step["tone"],
  });
  const own = fact(a, "Tax at your own rate");
  const fixed = fact(a, "Tax at fixed rates")?.value ?? null;
  const cess = fact(a, "Cess")?.value ?? null;
  const unknown = num(total.value) === null;
  // With no tax at all, the total says it once. A line that is not known stays, in words.
  const none = num(total.value) === 0;
  const tax = (label: string, value: Value, fresh = false) => ({ label, text: money(value), by: num(value) ?? 0, tone: "tax" as const, fresh });
  const steps = walk([
    ...[gain("Long-term", long.value), gain("Short-term", short.value)].filter((l) => l.by !== 0 || l.text === NOT_KNOWN).sort((x, y) => y.by - x.by),
    ...(num(free) ? [{ label: "Free amount", text: taken(free), by: -num(free)!, tone: "free" as const }] : []),
    ...(none ? [] : [tax("Tax before cess", fixed, true)]),
    ...(!none && own && num(own.value) !== 0 ? [tax("Tax at your own rate", own.value)] : []),
    ...(none ? [] : [tax("Cess", cess)]),
  ]);
  const rules = new Map(rows(a, "Rules that were used").map((r) => [r.Rule, r.Value]));
  const most = rules.get("Long gains on shares free each year") ?? null;
  const months = num(rules.get("Shares and share funds: long after"));
  const left = rows(a, "No result for these").length > 0;
  const part = left || a.status === "partial" || unknown;
  const verdict = unknown ? "The whole tax could not be worked out yet."
    : none ? left ? "Nothing to pay on what could be counted."
      : num(free) ? "Nothing to pay: your long-term gain is inside the free amount." : "Nothing to pay on these sales."
    : num(free) ? "You owe tax, though part of your gain is free." : "This is the tax you owe on your gains.";
  return {
    kind: "bill", verdict, totalText: money(total.value), steps, months,
    partText: !part ? "" : left ? "Some sales could not be counted. The tax may be different." : "Not complete: the tax may be different.",
    free: num(free) !== null && num(most) ? { part: num(free)! / num(most)!, usedText: money(free), mostText: money(most) } : null,
    lots: rows(a, "Sold lots, first in first out").map((r) => ({
      symbol: text(r.Symbol), from: text(r["Held from"]), to: text(r["Sold on"]),
      fromText: day(text(r["Held from"])), toText: day(text(r["Sold on"])), long: r.Held === "long",
      rateText: typeof r.Rate === "number" ? percent(r.Rate) : r.Rate === "free" ? "free of tax" : "your own rate",
      gainText: change(r.Gain, "INR"),
    })),
  };
}

const STEPS: Record<string, string> = {
  "Paid when you bought": "You had paid", "Charges of buying, without transaction tax": "Charges to buy",
  "Charges of selling, without transaction tax": "Charges to sell", "Transaction tax (STT)": "Transaction tax",
  "Income tax with cess": "Income tax", Left: "Left",
};

function readSale(a: Answer): View | null {
  const sheet = rows(a, "From the sale to what is left");
  const tax = fact(a, "Tax with cess");
  if (!sheet.length || !tax) return null;
  const steps = walk(sheet.map((r, i) => {
    const by = num(r.Amount) ?? 0, last = r.Step === "Left";
    return {
      label: STEPS[text(r.Step)] ?? text(r.Step), text: i === 0 || last ? money(r.Amount) : by > 0 ? `+${money(by)}` : taken(r.Amount), by,
      tone: (last ? "left" : r.Step === "Income tax with cess" && by <= 0 ? "tax" : by < 0 ? "free" : "gain") as Step["tone"],
      fresh: last,
    };
  }));
  const from = text(fact(a, "Taxed less from")?.value);
  const later = /^\d{4}-\d{2}-\d{2}$/.test(from) ? { from, fromText: day(from), lessText: money(fact(a, "Less tax then")?.value) } : null;
  const bought = text(fact(a, "Bought on")?.value);
  return {
    kind: "sale", steps, totalText: money(tax.value), partText: partly(a), bought, boughtText: day(bought), later,
    verdict: later ? `From ${later.fromText} the same sale is taxed less.` : "This is what the sale leaves you after tax.",
  };
}

function readCompare(a: Answer): View | null {
  const table = rows(a, "Side by side");
  if (!table.length || table[0]!["After tax"] === undefined) return null;
  // Without a tax rate there is no figure after tax: the ways are then ranked before it, in words.
  const known = table.some((r) => num(r["After tax"]) !== null);
  const by = known ? "After tax" : "Before tax";
  const best = Math.max(...table.map((r) => num(r[by]) ?? -Infinity));
  const ways = table.map((r): Way => ({
    name: text(r[""]), before: num(r["Before tax"]) ?? 0, after: num(r["After tax"]),
    beforeText: percent(r["Before tax"]), afterText: percent(r["After tax"]),
    moneyText: rough(r[`Money ${known ? "after" : "before"} tax on that day`], "INR"),
    best: num(r[by]) === best,
  }));
  const winner = ways.find((w) => w.best);
  if (!winner) return null;
  return {
    kind: "compare", moneyText: winner.moneyText, ways, known,
    verdict: known ? `${winner.name} leaves the most after tax, if the rates hold.`
      : `${winner.name} earns the most before tax; your tax is not known.`,
    partText: known ? partly(a) : "",
  };
}
