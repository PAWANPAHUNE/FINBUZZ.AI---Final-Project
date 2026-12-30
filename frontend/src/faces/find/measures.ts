/** The measures a person can pick for a rule, in the order in which they are asked for most. The
 *  server knows more of them: a rule with another one keeps its own words. Names and units are those
 *  of src/finbuzz/services/screens/measures.py; a test compares them. */
export interface Measure { title: string; unit: "x" | "%" | ""; how: How; start: number }
export const HOWS = ["below", "at most", "above", "at least"] as const;
export type How = (typeof HOWS)[number];

export const MEASURES: Measure[] = [
  { title: "Price on profit", unit: "x", how: "below", start: 25 },
  { title: "Price on book value", unit: "x", how: "below", start: 3 },
  { title: "Price on sales", unit: "x", how: "below", start: 3 },
  { title: "Return on equity", unit: "%", how: "above", start: 15 },
  { title: "Return on capital", unit: "%", how: "above", start: 15 },
  { title: "Net margin", unit: "%", how: "above", start: 10 },
  { title: "Debt on equity", unit: "x", how: "below", start: 0.5 },
  { title: "Growth of sales", unit: "%", how: "above", start: 10 },
  { title: "Growth of profit", unit: "%", how: "above", start: 10 },
  { title: "Dividend yield", unit: "%", how: "above", start: 2 },
  { title: "Rise in three months", unit: "%", how: "above", start: 0 },
  { title: "Rise in a year", unit: "%", how: "above", start: 0 },
  { title: "Below the high of a year", unit: "%", how: "below", start: 10 },
  { title: "Above the average of 200 days", unit: "%", how: "above", start: 0 },
  { title: "RSI of 14 days", unit: "", how: "below", start: 40 },
];

/** A distance by a name that does not say "above above" or "below below" with its rule. */
export const says = (title: string): string => title
  .replace(/^Above the average of (\d+) days$/, "Gap to the $1-day average")
  .replace(/^Below the high of /, "Fall from the high of ")
  .replace(/^Above the low of /, "Rise from the low of ");

export interface Rule { title: string; how: How; value: string; unit: string }

const LINE = new RegExp(`^(.+?) (${HOWS.join("|")}) (-?\\d+(?:\\.\\d+)?)(x|%)?$`);

/** "Price on profit below 25x" as words that can be changed. Anything else stays one line of text. */
export function readRule(line: string): Rule | string {
  const found = LINE.exec(line.trim());
  return found ? { title: found[1]!, how: found[2] as How, value: found[3]!, unit: found[4] ?? "" } : line;
}

export const sayRule = (rule: Rule | string): string => (typeof rule === "string" ? rule : `${rule.title} ${rule.how} ${rule.value}`);

export const startOf = (title: string): Rule | null => {
  const found = MEASURES.find((m) => m.title === title);
  return found ? { title, how: found.how, value: String(found.start), unit: found.unit } : null;
};
