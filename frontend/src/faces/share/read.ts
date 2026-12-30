import type { Answer, Table } from "../../api/types";
import { day, figure, money, NOT_KNOWN } from "../../lib/figures";

const factOf = (answer: Answer | undefined, label: string) => answer?.facts?.find((f) => f.label === label);
const tableOf = (answer: Answer | undefined, title: string): Table | undefined => answer?.tables?.find((t) => t.title === title);

export interface Sum { shown: string; at: number }
type Unit = "INR" | "USD";
const sumIn = (unit: Unit) => (value: unknown): Sum | null =>
  typeof value === "number" && Number.isFinite(value) ? { shown: money(value, unit), at: value } : null;

const shownFact = (answer: Answer | undefined, label: string) => {
  const found = factOf(answer, label);
  return found && found.value !== null ? figure(found.value, found.unit) : null;
};

/** Percent a year, five years long, that even the mildest case must ask before it is called very fast. */
const FAST = 15;

export function readShare(answer: Answer, more: Record<string, Answer> = {}) {
  const unit: Unit = answer.market === "US" ? "USD" : "INR", sum = sumIn(unit);
  const span = (low: unknown, high: unknown) => {
    const from = sum(low), to = sum(high);
    return from && to ? { low: from, high: to } : null;
  };
  const given = [answer, more["research.company"], more["charts.look"], more["research.fair_value"]];
  // One dossier is one share. An answer that names another share, or another price, stays out.
  const about = answer.data?.symbol;
  const priceOf = (a: Answer | undefined) => factOf(a, "Price")?.value;
  const all = given.filter((a) => {
    if (a === answer) return true;
    const name = a?.data?.symbol;
    if (about && name) return name === about;
    return priceOf(a) === undefined || priceOf(answer) === undefined || priceOf(a) === priceOf(answer);
  });
  const fair = all.find((a) => factOf(a, "Lowest case"));
  const company = all.find((a) => tableOf(a, "The parts of this report"));
  const chart = all.flatMap((a) => a?.charts ?? []).find((c) => c.kind === "candles");
  const looked = all.find((a) => factOf(a, "Momentum (RSI)"));

  const price = sum(factOf(company, "Price")?.value ?? factOf(fair, "Price")?.value ?? looked?.data?.close);
  const priceDay = factOf(company, "Day of the price")?.value ?? looked?.data?.day ?? fair?.data?.day;
  const days = (chart?.x ?? []).map((x, i) => {
    const close = chart?.series.close?.[i];
    return {
      day: day(String(x)), shown: money(close, unit),
      close: typeof close === "number" ? close : null,
    };
  });

  // The server works out a value from the profit and one from the cash, and says which of them fits.
  const way = fair?.data?.way === "free cash" ? "cash" : "profit";
  const grid = tableOf(fair, `Value of one share from its ${way}`)?.rows ?? [];
  const growth = grid.flatMap(([rate, dear, cheap]) => {
    const range = typeof rate === "number" ? span(cheap, dear) : null;
    return range ? [{ growth: figure(rate, "%"), ...range }] : [];
  });

  const warnings: { title: string; text: string; open?: string }[] = [];
  const least = shownFact(fair, "Growth the price assumes, least");
  const most = shownFact(fair, "Growth the price assumes, most");
  const sales = shownFact(fair, "Growth of sales so far");
  if (least && most && Number(factOf(fair, "Growth the price assumes, least")?.value) >= FAST) {
    warnings.push({
      title: "The price asks for very fast growth",
      text: `It assumes ${way} grows ${least} to ${most} a year for five years.${sales ? ` Sales grew ${sales} a year so far.` : ""}`,
      open: "research.fair_value",
    });
  }
  const parts = tableOf(company, "The parts of this report");
  const accounts = parts?.rows.find((r) => r[0] === "Accounts check");
  if (accounts) {
    warnings.push({ title: "The accounts check", text: String(accounts[1]), open: "research.forensic" });
  }

  // More kept than the business earned before interest and tax: the rest came from outside of it.
  const years = tableOf(company, "Year by year")?.rows ?? [];
  const newest = (name: string) => { const v = years.find((r) => String(r[0]).startsWith(name))?.at(-1); return typeof v === "number" ? v : null; };
  const earned = newest("Profit before interest, tax"), kept = newest("Net profit");
  const once = earned !== null && kept !== null && kept > 0 && kept > earned;
  if (once) {
    warnings.unshift({ title: "The profit is larger than what the business earned", text: `${unit === "INR" ? "In crore rupees, the" : "The"} last year shows ${figure(earned)} earned before interest and tax, and ${figure(kept)} of profit. The rest came from outside the business, such as from a part that was sold. So every figure that rests on this profit looks better than it is.` });
  }

  const signs = /^(\d+) warning/.exec(String(accounts?.[1] ?? ""));
  const value = span(factOf(fair, "Lowest case")?.value, factOf(fair, "Highest case")?.value);
  const whyNot = String(tableOf(company, "Not done and why")?.rows.find((r) => r[0] === "Fair value range")?.[1] ?? "");
  const symbol = all.map((a) => a?.data?.symbol).find((s) => typeof s === "string") as string | undefined;
  return {
    symbol: symbol ?? NOT_KNOWN,
    unit,
    day: day(typeof priceDay === "string" ? priceDay : undefined),
    price: price ?? { shown: NOT_KNOWN, at: null },
    days,
    value,
    /** What the value rests on: the profit, or the cash. */
    way,
    trend: company?.data?.trend ?? looked?.data?.trend,
    lender: /bank, insurer|finance company/.test(whyNot),
    growth,
    warnings,
    /** The one line that could change a decision. */
    alarm: once ? "Last year's profit holds money from outside its business. Look before you trust it."
      : signs && Number(signs[1]) > 0 ? "The accounts check raises a warning." : null,
    notDone: tableOf(company, "Not done and why")?.rows.map((r) => String(r[0])) ?? [],
    differs: !!tableOf(fair, "Where your results page and the data differ"),
    company: [
      ["Price on profit", "Price on profit"], ["Growth of sales, last year", "Growth of sales"],
      ["Kept from sales as profit", "Net profit kept from sales"], ["Return on owners' money", "Return on owners' money"],
      ["Debt on owners' money", "Debt on owners' money"],
    ].flatMap(([label, fact]) => {
      const shown = shownFact(company, fact!);
      return shown ? [{ label: label!, shown }] : [];
    }),
  };
}

export type Dossier = ReturnType<typeof readShare>;

const GOES: Record<string, string> = { up: "Rising", down: "Falling", sideways: "Without a clear trend" };

/** Where the price stands against what the profit or the cash supports, in words. It shows no figure. */
export function verdict(view: Dossier): string {
  const price = view.price.at, goes = GOES[String(view.trend)];
  if (!view.value && goes && price !== null) return view.lender ? `${goes}. What a bank or lender is worth cannot be read this way.` : `${goes}. What it is worth cannot be worked out.`;
  if (price === null || !view.value) return "What this share is worth cannot be worked out.";
  const where = price > view.value.high.at ? "is above" : price < view.value.low.at ? "is under" : "is within";
  return `The price ${where} what its ${view.way} supports.`;
}

/** How far under the price one gives up when nothing else is said: the usual of the size service. */
const USUAL_MOVES = 2;

/** What the page of the size takes along: the share, its price, and a stop under it by twice its usual
 *  move of a day. Without that move the person writes the stop. */
export function planOf(symbol: string, answer: Answer | null | undefined, price: number | null | undefined): Record<string, string> {
  const move = factOf(answer ?? undefined, "Usual move of a day (ATR)")?.value;
  if (typeof price !== "number") return { symbol };
  const stop = typeof move === "number" ? price - USUAL_MOVES * move : 0;
  return { symbol, entry: price.toFixed(2), ...(stop > 0 && { stop: stop.toFixed(2) }), ...(answer?.market === "US" && { market: "US" }) };
}
