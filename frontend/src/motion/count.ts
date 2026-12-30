// A figure that stands alone, and what is shown of it on the way up. Nothing is worked out from it.

export interface Figure { head: string; value: number; places: number; tail: string; text: string }

/** A sign and a coin, one number, and a short word after it. A sentence, a day or a time is none. */
const ONE = /^([+\u2212-]?[₹$]?)(\d[\d,]*(?:\.(\d+))?)(%|×| (?:crore|lakh|of \d+|shares?|days?|months?|years?))?$/;
const YEAR = /^(19|20)\d\d$/;

export function figureIn(written: string): Figure | null {
  const text = written.trim(), found = YEAR.test(text) ? null : ONE.exec(text);
  if (!found) return null;
  const value = Number(found[2]!.replaceAll(",", ""));
  return value > 0 ? { head: found[1]!, value, places: found[3]?.length ?? 0, tail: found[4] ?? "", text } : null;
}

/** `part` from 0 to 1, quick at first. At 1 it is the figure as it was written. */
export function frameOf({ head, value, places, tail, text }: Figure, part: number): string {
  if (part >= 1) return text;
  const now = value * (1 - (1 - part) ** 3);
  return head + now.toLocaleString(head.includes("$") ? "en-US" : "en-IN", { minimumFractionDigits: places, maximumFractionDigits: places }) + tail;
}
