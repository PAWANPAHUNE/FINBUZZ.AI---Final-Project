import type { Answer, Chart, Fact, Table, Value } from "../api/types";
import { direction, figure, rough } from "../lib/figures";
import { isChange, isNumber, isNumeric } from "./words";

/* How the answer of any service is drawn: one figure, one sentence, one picture. Which of the shapes it
   gets is read from the answer. Nothing is worked out here but where a rod ends. */

export interface Head { verdict: string; figure?: string; under?: string; tone?: "loss" | "gain" }
export interface Rod { name: Value; label: string; from: number; to: number; way: -1 | 0 | 1 }
export type Drawing =
  | { kind: "chart"; chart: Chart }
  | { kind: "rods"; title: string; name: string; unit: string; of: string; rods: Rod[]; zero: number; more: number }
  /** `heads`: over figures and short words, which say little without them. Sentences need none. */
  | { kind: "names"; title: string; rows: { name: Value; says: Value[]; state: Value }[]; name: string; says: string[]; state: string; heads: boolean; more: number }
  | { kind: "facts"; facts: Fact[] }
  | { kind: "parts"; parts: { title: string; says: string }[]; more: number }
  | { kind: "text"; text: string }
  /** Nothing to draw: the rest of what was said. */
  | { kind: "none"; says: string };

const CODE = /^[A-Z]{2,}([_ ][A-Z]{2,})+$/;
/** "TRADING_ALLOWED" is a word for programs. */
const worded = (text: string) => (CODE.test(text) ? text[0] + text.slice(1).toLowerCase().replaceAll("_", " ") : text);
/** "1 days" is "1 day". */
const shownOf = (f: Fact) => worded(figure(f.value, f.unit)).replace(/^(1 [a-z]+)s$/, "$1");
const LONG = 14;
/** "Missing for that" needs the line before it. */
const POINTS_BACK = /\b(that|this|it)$/i, SAYS_NOTHING = /^(not |never |no |none|unknown)/i;

const sentences = (headline: string) => headline.split(/(?<=[.!?])\s+(?=[\p{Lu}\d₹$])/u);
/** The first sentence. The rest of a long headline stands under "Every figure". */
export const firstOf = (headline: string) => sentences(headline)[0] ?? "";
const MOST_WORDS = 16;
const plain = (text: string) => text.replaceAll("\u2212", "-");

export function headOf(answer: Pick<Answer, "headline" | "facts">): Head {
  const [first = "", second = ""] = sentences(answer.headline), said = plain(answer.headline);
  // "₹18,476 of ₹49,000" speaks of the first one. A headline may leave out the paise and the sign.
  const reads = (s: string, text: string) => s !== "0" && new RegExp(`(?<![\\d.,]|\\d (?:of|for) )${plain(s).replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![\\d%]|[.,]\\d)`).test(text);
  const has = (f: Fact, text = said) => reads(shownOf(f), text) || (!!f.unit && Math.abs(Number(f.value)) >= 100 && reads(rough(Math.abs(Number(f.value)), f.unit), text));
  const numbers = answer.facts.filter((f) => isNumber(f.value));
  const main = numbers.find((f) => f.unit && has(f)) ?? numbers.find((f) => has(f)) ?? numbers.find((f) => f.unit && Number(f.value) !== 0 && !POINTS_BACK.test(f.label))
    ?? answer.facts.find((f) => typeof f.value === "string" && !isNumber(f.value) && shownOf(f).length <= LONG && !SAYS_NOTHING.test(f.value) && !/^since$/i.test(f.label));
  // A figure of the second sentence brings that sentence along, when both together stay short.
  const both = `${first} ${second}`, verdict = main && second && !has(main, plain(first)) && has(main, plain(second)) && both.split(/\s+/).length <= MOST_WORDS ? both : first;
  if (!main) return { verdict };
  const way = isNumber(main.value) && isChange(main.label) ? direction(main.value) : 0;
  return { verdict, figure: shownOf(main), under: main.label.toLowerCase() === main.label.toUpperCase() ? main.label : lower(main.label), ...(way && { tone: way > 0 ? "gain" as const : "loss" as const }) };
}
/** "Most loss" goes on as "most loss"; "PPF" and "INFY" stay. */
export const lower = (text: string) => (/^\p{Lu}\p{Ll}|^\p{Lu}\s/u.test(text) ? text[0]!.toLowerCase() + text.slice(1) : text);

const RODS = 8, NAMES = 6;

export function drawingOf(answer: Answer): Drawing {
  const chart = answer.charts.find((c) => c.x.length > 1);
  if (chart) return { kind: "chart", chart };
  if (answer.text) return { kind: "text", text: answer.text };
  if (answer.parts?.length) {
    const parts = answer.parts.map((p) => ({ title: p.title, says: firstOf(p.headline) }));
    return { kind: "parts", parts: parts.slice(0, NAMES), more: Math.max(0, parts.length - NAMES) };
  }
  // The server puts what matters most first. A table of figures only, such as a grid of cases, needs its heads.
  const head = headOf(answer), facts = factsOf(answer);
  for (const table of answer.tables.filter((t) => t.rows.length > 1)) {
    const rods = rodsOf(table, head);
    if (rods) return rods;
    if (!table.columns.every((_, n) => isNumeric(table, n))) return namesOf(table);
  }
  const one = answer.tables.find((t) => t.rows.length === 1 && t.columns.length > 1);
  if (one && facts.length < 2) return namesOf(one);
  // Without a figure the reason stands there: what else was said, or what the server noted first.
  return facts.length ? { kind: "facts", facts } : { kind: "none", says: answer.headline.slice(head.verdict.length).trim() || answer.notes.slice(0, 2).join(" ") };
}

/** The other figures of the answer: at most four, and none that says nothing. */
function factsOf(answer: Answer): Fact[] {
  const main = headOf(answer);
  const rest = answer.facts.filter((f) => f.value !== null && typeof f.value !== "boolean" && !(isNumber(f.value) ? Number(f.value) === 0 : SAYS_NOTHING.test(String(f.value))) && String(f.value ?? "").length <= 24 && !(shownOf(f) === main.figure && (main.under ?? "") === lower(f.label)));
  const good = rest.filter((f) => isNumber(f.value) && f.unit);
  return [...good, ...rest.filter((f) => !good.includes(f))].slice(0, 4).map((f) => (typeof f.value === "string" ? { ...f, value: isNumber(f.value) ? f.value : worded(f.value) } : f));
}

/** "Case 1", "Case 2": a grid, whose first row may be another quantity than the next. */
const A_CASE = /^case \d+$/i, A_COUNT = /^(row|no\.?|number|rank|year|month|day|days|age|from|step)$/i;

/** One rod for each row, from the line of nothing to its figure. */
function rodsOf(table: Table, head: Head): Drawing | null {
  const right = table.columns.map((name, n) => ({ name, n, unit: table.units[n] ?? "" })).filter((c) => c.n > 0 && isNumeric(table, c.n) && !A_COUNT.test(c.name.trim()) && !A_CASE.test(c.name.trim()));
  if (isNumeric(table, 0) && !A_COUNT.test(table.columns[0]!.trim())) return null;
  const known = right.filter((c) => new Set(table.rows.map((r) => Number(r[c.n] ?? NaN))).size > 1);
  const about = `${head.under ?? ""} ${table.title}`.toLowerCase(), same = (c: (typeof known)[number]) => about.includes(c.name.toLowerCase().split(" ")[0]!);
  const best = known.find((c) => c.unit && same(c)) ?? known.find((c) => c.unit) ?? known.find(same) ?? known[0];
  if (!best || (!best.unit && table.columns.length > 5)) return null;
  const rows = table.rows.filter((r) => r[best.n] !== null && r[best.n] !== undefined);
  if (rows.length < 2) return null;
  // The first column that tells the rows apart: "Pandemic 2020" on each of them does not.
  const told = table.columns.findIndex((_, n) => n !== best.n && (n === 0 || !isNumeric(table, n)) && new Set(rows.map((r) => r[n])).size > 1), name = Math.max(0, told);
  const seen = rows.slice(0, RODS), values = seen.map((r) => Number(r[best.n])), low = Math.min(0, ...values), high = Math.max(0, ...values), room = high - low || 1;
  const at = (v: number) => ((v - low) / room) * 100, way = isChange(best.name) || low < 0;
  return {
    kind: "rods", title: table.title, of: best.name, unit: best.unit, name: table.columns[name] ?? "", zero: at(0), more: rows.length - seen.length,
    rods: seen.map((r, n) => ({ name: isNumber(r[name]) ? `${table.columns[name]} ${r[name]}` : r[name] ?? null, label: figure(r[best.n], best.unit), from: at(Math.min(0, values[n]!)), to: at(Math.max(0, values[n]!)), way: way ? direction(values[n]!) : 0 })),
  };
}

const STATE = /^(state|status|passed|verdict|result|answer|how sure)$/i, SHORT = 60, WORD = 26, A_DAY = /^\d{4}-\d\d-\d\d/;

/** A list: what each thing is called, what is said of it, and its state. */
function namesOf(table: Table): Drawing {
  const cells = (n: number) => table.rows.map((r) => String(r[n] ?? "")), ids = /^[0-9a-f]{8}(-[0-9a-f]{4})?/i;
  const text = (n: number) => table.rows.some((r) => typeof r[n] === "string" && /\p{L}/u.test(r[n]) && r[n].length <= SHORT) && !cells(n).every((c) => ids.test(c));
  const all = table.columns.map((_, n) => n), state = all.findIndex((n) => n > 0 && STATE.test(table.columns[n]!.trim()));
  const named = all.filter((n) => n !== state && text(n));
  // What tells the rows apart: a group that stands on each of them does not.
  // Neither does the time at which it was fetched, but a list that begins with its days is one of days.
  const plainly = named.filter((n) => n === 0 || !cells(n).some((c) => A_DAY.test(c)));
  const name = plainly.find((n) => new Set(cells(n)).size > table.rows.length * 0.9) ?? plainly[0] ?? named[0] ?? 0;
  // What says most of it, not the first short word beside it.
  const seen = table.rows.slice(0, NAMES);
  const long = all.map((n) => (n === name || n === state || /^(unit)?$/i.test(table.columns[n]!.trim()) ? 0 : Math.min(SHORT, seen.reduce((sum, r) => sum + (r[n] === null || ids.test(String(r[n])) ? 0 : A_DAY.test(String(r[n])) ? 10 : String(r[n]).length), 0) / seen.length)));
  const most = Math.max(...long), heads = most > 0 && most <= WORD;
  // One sentence, or the first two short things side by side under their heads.
  const says = most <= 0 ? [] : heads ? all.filter((n) => long[n]! > 0).slice(0, 2) : [long.indexOf(most)];
  return {
    kind: "names", title: table.title, name: table.columns[name] ?? "", says: says.map((n) => table.columns[n]!), state: table.columns[state] ?? "", heads, more: Math.max(0, table.rows.length - NAMES),
    rows: seen.map((r) => ({ name: r[name] ?? null, says: says.map((n) => r[n] ?? null), state: state < 0 ? null : r[state] ?? null })),
  };
}
