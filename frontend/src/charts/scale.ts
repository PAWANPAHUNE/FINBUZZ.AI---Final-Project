import type { Value } from "../api/types";
import { figure } from "../lib/figures";

/** Figures are shown with two places, so a step must not have more: ₹0.025 would read ₹0.03. */
const LEAST = 0.01;
const twoPlaces = (s: number) => Math.abs(s * 100 - Math.round(s * 100)) < 1e-6 && s >= LEAST;

/** Round values that cover the range, as web/draw.py finds them. `whole`: years and ages have no halves. */
export function steps(low: number, high: number, count = 4, whole = false): number[] {
  if (high <= low && low === 0) high = 1;
  if (high <= low) [low, high] = [low - (Math.abs(low) || 1) * 0.05, high + (Math.abs(high) || 1) * 0.05];
  const raw = whole ? Math.max(1, (high - low) / count) : (high - low) / count;
  const size = 10 ** Math.floor(Math.log10(raw));
  const step = (whole ? [1, 2, 5, 10] : [1, 2, 2.5, 5, 10]).map((m) => m * size).find((s) => s >= raw * 0.999 && twoPlaces(s)) ?? LEAST;
  const first = Math.floor(low / step + 1e-9), last = Math.ceil(high / step - 1e-9);
  return Array.from({ length: last - first + 1 }, (_, n) => Number(((first + n) * step).toPrecision(12)));
}

/** A figure on an axis: as everywhere, without zeros at the end of its decimals. */
export function onAxis(value: number, unit: string): string {
  return figure(value, unit || " ").trim().replace(/(\.\d)0(?!\d)/, "$1").replace(/\.0(?!\d)/, "");
}

export interface Part { from: number; to: number; label: string; dark: boolean }

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const month = (text: string) => MONTHS[Number(text.slice(5, 7)) - 1] ?? "";

/** The ways to cut time, from fine to coarse, beginning with hours for figures of one day: the key of a place, its words, and the longer words
 *  for the first part in sight and for the first of a year. */
interface Cut { key: (t: string) => string; label: (t: string) => string; long: (t: string) => string; odd: (k: string) => boolean }
const CUTS: Cut[] = [
  { key: (t) => t.slice(0, 10), label: (t) => String(Number(t.slice(8, 10))), long: (t) => `${Number(t.slice(8, 10))} ${month(t)}`, odd: (k) => Math.floor(Date.parse(k) / 864e5) % 2 === 1 },
  { key: (t) => t.slice(0, 7), label: month, long: (t) => `${month(t)} ${t.slice(0, 4)}`, odd: (k) => Number(k.slice(5)) % 2 === 1 },
  { key: (t) => t.slice(0, 4), label: (t) => t.slice(0, 4), long: (t) => t.slice(0, 4), odd: (k) => Number(k) % 2 === 1 },
  { key: (t) => String(Math.floor(Number(t.slice(0, 4)) / 5)), label: (t) => t.slice(0, 4), long: (t) => t.slice(0, 4), odd: (k) => Number(k) % 2 === 1 },
];
const HOURS: Cut[] = [{ key: (t) => t.slice(0, 2), label: (t) => t, long: (t) => t, odd: (k) => Number(k) % 2 === 1 }];
/** Hours of more than one day: the first of a day has its name. */
const OF_DAYS: Cut = { key: (t) => t.slice(0, 13), label: (t) => t.slice(11, 16), long: (t) => `${Number(t.slice(8, 10))} ${month(t)}`, odd: (k) => Number(k.slice(11)) % 2 === 1 };
/** A part narrower than this has no room for its name. */
const LEAST_PART = 30;

/** The axis of time as the frame of a map: day by day, month by month or year by year, whichever
 *  is the finest that can be read. `each` is the width of one place. */
export function frame(x: Value[], from: number, to: number, each: number): Part[] {
  const first = Math.max(0, from), last = Math.min(x.length - 1, to);
  if (last < first) return [];
  const text = (n: number) => String(x[n]);
  const cuts = /^\d{2}:\d{2}$/.test(text(0)) ? HOURS : /^\d{4}-\d{2}-\d{2}.\d{2}:/.test(text(0)) ? [OF_DAYS, ...CUTS] : /^\d{4}-\d{2}/.test(text(0)) ? CUTS : [];
  for (const cut of cuts) {
    const parts: Part[] = [];
    let held = "";
    for (let n = first; n <= last; n++) {
      const key = cut.key(text(n));
      if (key === held) { parts.at(-1)!.to = n; continue; }
      const turn = parts.length === 0 || (cut === CUTS[1] && key.endsWith("-01")) || (cut === CUTS[0] && key.slice(0, 7) !== held.slice(0, 7)) || (cut === OF_DAYS && key.slice(0, 10) !== held.slice(0, 10));
      parts.push({ from: n, to: n, label: turn ? cut.long(text(n)) : cut.label(text(n)), dark: cut.odd(key) });
      held = key;
    }
    if (((last - first + 1) * each) / parts.length >= LEAST_PART || cut === cuts.at(-1)) return parts;
  }
  // Not days and not hours: names at even steps.
  const step = Math.max(1, Math.ceil((LEAST_PART * 3) / each));
  const parts: Part[] = [];
  for (let n = first - (first % step); n <= last; n += step) parts.push({ from: Math.max(n, first), to: Math.min(last, n + step - 1), label: figure(x[Math.max(n, first)]), dark: (n / step) % 2 === 1 });
  return parts;
}

export interface Period { label: string; from: number }

/** Periods by the calendar, counted back from the last day. Only those that cut something off. */
export function periods(x: Value[]): Period[] {
  const last = String(x.at(-1));
  if (x.length < 30 || !/^\d{4}-\d{2}-\d{2}/.test(last)) return [];
  const found: Period[] = [];
  for (const [months, label] of [[1, "1 month"], [3, "3 months"], [6, "6 months"], [12, "1 year"], [36, "3 years"], [60, "5 years"]] as const) {
    const day = back(last, months);
    const from = x.findIndex((v) => String(v).slice(0, 10) >= day);
    if (from > 0 && x.length - from >= 5) found.push({ label, from });
  }
  return found.length ? [...found, { label: "All", from: 0 }] : [];
}

/** The same day so many months earlier: 31 May minus three months is 28 February. */
export function back(day: string, months: number): string {
  const [y, m, d] = day.slice(0, 10).split("-").map(Number) as [number, number, number];
  const whole = y * 12 + (m - 1) - months;
  const year = Math.floor(whole / 12), at = whole % 12;
  const most = new Date(Date.UTC(year, at + 1, 0)).getUTCDate();
  return `${year}-${String(at + 1).padStart(2, "0")}-${String(Math.min(d, most)).padStart(2, "0")}`;
}
