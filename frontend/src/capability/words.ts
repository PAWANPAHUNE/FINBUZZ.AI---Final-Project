// The small decisions about how a value of an answer reads. What a figure is worth is the
// server's; this file only knows the words around it.
import type { Answer, OutputClass, SourceRef, Table, Value } from "../api/types";
import { day, figure, moment, NOT_KNOWN } from "../lib/figures";
import { readOf } from "../lib/sources";

const NUMBER = /^\s*[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?\s*$/i;
/** Columns and facts that hold a change. The answer has no mark for it, so the name decides. */
const CHANGE = /^(?:short-term |long-term )?gains?\b(?! or loss of)|^(?:change|move|result|drift|profit)\b|\bchanges by$|\bmoved$|^\d+ (?:day|week|month|year)s?$/i;

export const isNumber = (v: Value | undefined): boolean => typeof v === "number" || (typeof v === "string" && NUMBER.test(v));
/** "Gain needed" and "Move needed" are sizes, not something that happened. */
export const isChange = (name: string) => CHANGE.test(name.trim()) && !/\bneeded\b/i.test(name);

/** A column stands to the right when every value that is known is a figure. */
export function isNumeric(table: Pick<Table, "rows">, column: number): boolean {
  const known = table.rows.map((r) => r[column]).filter((v) => v !== null && v !== undefined && v !== "");
  return known.length > 0 && known.every(isNumber);
}

/** "charges_missing" is a word for programs. */
export function plainCode(code: string): string {
  const words = code.replace(/^.*:/, "").replaceAll("_", " ").trim();
  return words ? words[0]!.toUpperCase() + words.slice(1) : "";
}

export const KINDS: Record<OutputClass, string> = {
  data: "Figures as their source gives them",
  calculation: "Worked out by code, not by a model",
  commentary: "Words about figures",
  security_opinion: "An opinion on investments, for your own use",
};

/** A service that had a part done by a model says so itself. */
export function whatItIs(answer: Pick<Answer, "output_class" | "data">): string {
  const how = (answer.data as { made_how?: unknown } | null | undefined)?.made_how;
  return typeof how === "string" && how ? how : KINDS[answer.output_class];
}

/** A day that the server kept as midnight has no hour. */
export function dated(at: string | null | undefined): string {
  if (!at) return NOT_KNOWN;
  return /T00:00:00(?:\.0+)?(?:Z|\+00:00)?$/.test(at) ? day(at.slice(0, 10)) : moment(at);
}

/** Each source once, with what was read from it. */
export function bySource(sources: SourceRef[]): { name: string; read: string[] }[] {
  const found = new Map<string, Set<string>>();
  for (const { name, what } of readOf(sources)) found.set(name, (found.get(name) ?? new Set()).add(what));
  return [...found].map(([name, read]) => ({ name, read: [...read] }));
}

/** The text of a cell for a spreadsheet: the figure as shown, without ₹, % and commas. */
export function forSheet(value: Value | undefined, unit: string): string {
  if (value === null || value === undefined) return "";
  // A figure in words without a unit is shown as it came: a code, an id, a rate with four places.
  if (isNumber(value) && typeof value === "string" && !unit) return value.trim();
  if (isNumber(value)) return figure(value, unit === "USD" ? unit : "x").replace(/[^\d.\u2212-]/g, "").replace("\u2212", "-");
  const text = figure(value, unit).replace(/\s+/g, " ").trim();
  // A headline that begins with = would be worked out by the spreadsheet.
  return /^[=+\-@]/.test(text) ? `'${text}` : text;
}

export const UNITS: Record<string, string> = { INR: "₹", USD: "$" };
