import type { Chart, ChartKind, Mark, Table, Value } from "../api/types";
import { figure } from "../lib/figures";

/** More lines than this cannot be told apart. The table has all. */
export const MOST_SERIES = 8;
const MOST_PARTS = 6;
const SIDES = ["open", "high", "low", "close"] as const;
const VOLUME = "volume";
const DAY = /^\d{4}-\d{2}-\d{2}$/;
const MOMENT = /^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}/;
const HOUR = /^\d{2}:\d{2}$/;

export type Drawn = "time" | "bars" | "plot" | "pie" | "heat" | "none";
export interface Row { name: string; values: (number | null)[] }
export interface Note { label: string; y: number | null; n: number | null; yours: boolean }

/** A chart as it can be drawn. Its figures are only turned into numbers, never changed. */
export interface Read {
  title: string;
  unit: string;
  kind: ChartKind;
  drawn: Drawn;
  /** What stands along the chart, in the order of the drawing. */
  x: Value[];
  /** Days and moments as the axis cuts them: a moment stands under its day in India. */
  clock: Value[];
  /** x as numbers, when it is a row of numbers that goes up, or a scatter. */
  along: number[] | null;
  rows: Row[];
  candles: { open: (number | null)[]; high: (number | null)[]; low: (number | null)[]; close: (number | null)[] } | null;
  volume: (number | null)[] | null;
  marks: Note[];
  /** What the drawing leaves out or does another way, in plain words. */
  notes: string[];
  table: Table;
  /** The day and every figure of one place, for the line under the chart and for a screen reader. */
  say: (n: number) => string;
}

export function numberOf(value: unknown): number | null {
  if (typeof value === "boolean" || value === null || value === undefined || value === "") return null;
  const found = Number(value);
  return Number.isFinite(found) ? found : null;
}

/** A moment as its day and hour in India, so that the axis and the words say the same day. */
function inIndia(value: Value): Value {
  return typeof value === "string" && MOMENT.test(value) && /(Z|[+-]\d{2}:?\d{2})$/.test(value) ? new Date(value).toLocaleString("sv-SE", { timeZone: "Asia/Kolkata" }) : value;
}
const when = (value: Value) => String(inIndia(value));

const lower = (name: string) => name.trim().toLowerCase();

export function read(chart: Chart): Read {
  const names = Object.keys(chart.series);
  const unitOf = (name: string) => (lower(name) === VOLUME ? "" : chart.unit);
  const allDays = chart.x.length > 0 && chart.x.every((v) => typeof v === "string" && (DAY.test(v) || MOMENT.test(v)));
  const hours = chart.x.length > 0 && chart.x.every((v) => typeof v === "string" && HOUR.test(v));
  const way = chart.kind !== "heat" && chart.kind !== "pie" && (allDays || hours) ? order(chart.x.map((v) => (hours ? String(v) : allDays && chart.x.every((w) => DAY.test(String(w))) ? String(v) : new Date(String(v)).valueOf()))) : 0;
  // Newest first is drawn from left to right all the same. The table keeps the order it came in.
  // Candles in no order are put in the order of their days.
  const sorted = chart.kind === "candles" && way === 0 && (allDays || hours) ? chart.x.map((_, n) => n).sort((a, b) => (when(chart.x[a]!) < when(chart.x[b]!) ? -1 : 1)) : null;
  const place = <T,>(values: readonly T[]): T[] => (sorted && values.length === sorted.length ? sorted.map((n) => values[n]!) : way < 0 ? [...values].reverse() : [...values]);

  const x = place(chart.x);
  const given = Object.fromEntries(names.map((n) => [n, place(chart.series[n]!)]));
  const numbers: Row[] = names.map((name) => ({ name, values: given[name]!.map(numberOf) }));
  const notes: string[] = [];
  const base = {
    title: chart.title, unit: chart.unit, kind: chart.kind, x, clock: x.map(inIndia), along: null, rows: numbers, candles: null, volume: null, marks: [] as Note[], notes,
    table: {
      title: `Figures of ${chart.title}`, told: false,
      columns: [allDays ? "Day" : hours ? "Time" : chart.x.every((v) => typeof v === "number") ? "At" : "Name", ...names],
      units: ["", ...names.map(unitOf)],
      rows: chart.x.map((at, n) => [at, ...names.map((name) => chart.series[name]![n] ?? null)]),
    } satisfies Table,
    say: (n: number) => {
      const held = chart.kind === "scatter" ? names.filter((name) => numberOf(given[name]?.[n]) !== null) : names;
      return `${figure(x[n])}: ${(held.length ? held : names).map((name) => `${name} ${figure(given[name]?.[n], unitOf(name))}`).join(", ")}`;
    },
  };
  const none = (why: string): Read => ({ ...base, drawn: "none", notes: [why] });
  if (!x.length || !numbers.some((r) => r.values.some((v) => v !== null))) return none("There are no figures to draw.");
  if (numbers.some((r) => r.values.length !== x.length)) return none("This chart could not be drawn: its rows do not have the same length.");

  const marks = marksOf(chart.marks ?? [], x, notes);
  if (chart.kind === "candles") {
    const side = (name: string) => numbers.find((r) => lower(r.name) === name)?.values;
    const [open, high, low, close] = SIDES.map(side);
    if (!open || !high || !low || !close) return none("This chart could not be drawn: candles need open, high, low and close.");
    const lines = numbers.filter((r) => ![...SIDES, VOLUME].includes(lower(r.name)));
    return { ...base, drawn: "time", marks, candles: { open, high, low, close }, volume: side(VOLUME) ?? null, rows: few(lines, notes) };
  }
  if (chart.kind === "heat") return { ...base, drawn: "heat", marks: [] };
  if (chart.kind === "pie") {
    const parts = numbers[0]!.values;
    const why = numbers.length > 1 ? "It has more than one row, so it is drawn as bars."
      : parts.some((v) => v === null || v < 0) ? "A part is below zero or not known, so it is drawn as bars and not as a pie."
      : !parts.some((v) => v! > 0) ? "Every part is zero, so it is drawn as bars."
      : parts.length > MOST_PARTS ? `A pie of ${parts.length} parts cannot be read, so it is drawn as bars.` : "";
    if (!why) return { ...base, drawn: "pie", marks: [] };
    notes.push(why);
    return { ...base, drawn: "bars", marks, rows: few(numbers, notes) };
  }
  if (chart.kind === "bar") return { ...base, drawn: "bars", marks, rows: few(numbers, notes) };
  if (chart.kind !== "scatter" && way !== 0) return { ...base, drawn: "time", marks, rows: few(numbers, notes) };
  const scatter = chart.kind === "scatter";
  // A decimal comes as text. A point without a place cannot be drawn, and is said.
  const values = x.map(numberOf);
  const inNumbers = x.every((v, n) => values[n] !== null || (scatter && v === null)) && values.some((v) => v !== null);
  const along = inNumbers && (scatter || order(values as number[]) > 0) ? values.map((v) => v ?? values.find((w) => w !== null)!) : null;
  if (along && values.includes(null)) {
    const lost = values.filter((v) => v === null).length;
    notes.push(`${lost} ${lost === 1 ? "point has" : "points have"} no place on the axis below and ${lost === 1 ? "is" : "are"} not drawn. The figures have all.`);
    for (const r of numbers) r.values = r.values.map((v, n) => (values[n] === null ? null : v));
  }
  // Each point its own name: one colour, and the name beside the point.
  const single = chart.kind === "scatter" && numbers.every((r) => r.values.filter((v) => v !== null).length === 1);
  return { ...base, drawn: "plot", marks, along, rows: single ? numbers : few(numbers, notes) };
}

/** 1 when every value is above the one before, -1 when below, else 0. */
function order(values: (string | number)[]): -1 | 0 | 1 {
  if (values.length < 2) return 0;
  const up = values.every((v, n) => n === 0 || v > values[n - 1]!);
  return up ? 1 : values.every((v, n) => n === 0 || v < values[n - 1]!) ? -1 : 0;
}

function few(rows: Row[], notes: string[]): Row[] {
  if (rows.length <= MOST_SERIES) return rows;
  notes.push(`Only the first ${MOST_SERIES} of ${rows.length} rows are drawn. The figures below have all.`);
  return rows.slice(0, MOST_SERIES);
}

/** A mark with a place and a height is a point, with a height alone a level, with a place alone an
 *  event. It is the person's own only when the chart says so: a support level is not their trade. */
function marksOf(marks: Mark[], x: Value[], notes: string[]): Note[] {
  const places = new Map(x.map((v, n) => [String(v), n]));
  const found: Note[] = [];
  for (const m of marks) {
    const label = String(m.label ?? ""), y = numberOf(m.y);
    const has = m.x !== undefined && m.x !== null && m.x !== "";
    const n = has ? places.get(String(m.x)) ?? null : null;
    if (has && n === null) notes.push(`${label ? `“${label}”` : "A mark"} of ${figure(m.x)} is not on this chart: it has no figure for that.`);
    else if (n !== null || y !== null) found.push({ label, y, n, yours: m.yours === true });
  }
  return found;
}

/** A level says its figure, unless its words hold one already. */
export function labelOf(mark: Note, unit: string): string {
  return mark.n !== null || mark.y === null || /\d/.test(mark.label) ? mark.label : `${mark.label} ${figure(mark.y, unit)}`.trim();
}

/** An area that is never above zero is a fall below the high, and is red. */
export const isFall = (read: Read) => read.kind === "area" && read.rows.length === 1 && read.rows[0]!.values.every((v) => v === null || v <= 0);
/** The line of one price is ink. */
export const isPrice = (read: Read) => read.rows.length === 1 && read.kind === "line" && ["close", "price"].includes(lower(read.rows[0]!.name));

/** Two to five lines are named at their ends. */
export const named = (read: Read) => !read.candles && ["line", "area"].includes(read.kind) && read.rows.length > 1 && read.rows.length <= 5;
