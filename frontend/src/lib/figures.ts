// The one place where a figure becomes text. It does what services/words.py does on the server, so
// the old page, a report and this app show the same figure. `figures.cases.json` is checked on both
// sides. Nothing here is worked out: never add up, compare with a limit, or round a second time.
import type { Value } from "../api/types";

export const NOT_KNOWN = "not known";
const MINUS = "\u2212";
const INDIA = "Asia/Kolkata";
const DAY = /^\d{4}-\d{2}-\d{2}$/;
/** What is counted one by one: 1 day, 2 days. "1 times" stays, because a ratio is no count. */
const ONES = ["days", "months", "years", "minutes", "shares", "units", "holdings", "contracts"];
const MOMENT = /^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}[\d:.+Z-]*$/;

function read(value: unknown): number | null {
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  if (typeof value !== "string" || !/^\s*[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?\s*$/i.test(value)) return null;
  const found = Number(value);
  return Number.isFinite(found) ? found : null;
}

/** 12,34,567.80. A half goes to the even digit, as on the server. */
function grouped(size: number, places: 0 | 2, western = false): string {
  // Above this toFixed writes 1e+21.
  let text = size >= 1e21 ? BigInt(size).toString() : size.toFixed(places);
  if (places === 2 && Math.abs((size * 8) % 2) === 1) {
    const cents = Math.floor(size * 100);
    text = ((cents % 2 ? cents + 1 : cents) / 100).toFixed(2);
  }
  const [whole = "", part] = text.split(".");
  const head = whole.slice(0, -3);
  const shown = western
    ? whole.replace(/(?<=\d)(?=(\d{3})+$)/g, ",")
    : head && `${head.replace(/(?<=\d)(?=(\d\d)+$)/g, ",")},${whole.slice(-3)}`;
  return (shown || whole) + (part ? `.${part}` : "");
}

function signed(found: number, shown: string): string {
  return found < 0 && /[1-9]/.test(shown) ? MINUS : "";
}

/** An amount of money. Two places, or none when it is whole. Dollars always have two. */
export function money(amount: Value | undefined, currency: "INR" | "USD" = "INR"): string {
  const found = read(amount);
  if (found === null) return NOT_KNOWN;
  const size = Math.abs(found);
  const shown = currency === "USD" ? grouped(size, 2, true) : grouped(size, Number.isInteger(size) ? 0 : 2);
  return `${signed(found, shown)}${currency === "USD" ? "$" : "₹"}${shown}`;
}

/** Without places, for a figure that is read at one look: 14.61% is 15%, ₹1,57,717.70 is ₹1,57,718.
 *  Only where the exact one is one press away. `say`: `change` puts + before a gain. What is under a half of one stays as it is. */
export function rough(value: Value | undefined, unit = "", say: typeof change = figure): string {
  const found = read(value);
  return say(found === null || Math.abs(found) < 0.5 ? value : Math.sign(found) * Math.round(Math.abs(found)), unit);
}

/** A plain figure with its unit: 1,204.50 shares. */
export function number(value: Value | undefined, unit = ""): string {
  const found = read(value);
  if (found === null) return NOT_KNOWN;
  const shown = grouped(Math.abs(found), Number.isInteger(found) ? 0 : 2);
  return `${signed(found, shown)}${shown} ${unit}`.trim();
}

/** 8 is 8%. */
export function percent(value: Value | undefined): string {
  const shown = number(value);
  return shown === NOT_KNOWN ? shown : `${shown}%`;
}

/** The same with + before a gain. Only for a change, never for an amount. */
export function change(value: Value | undefined, unit: string): string {
  const found = read(value);
  const shown = figure(value, unit);
  return found !== null && found > 0 && /[1-9]/.test(shown) ? `+${shown}` : shown;
}

/** 1 a gain, -1 a loss, 0 neither or not known. For the colour beside the sign. */
export function direction(value: Value | undefined): -1 | 0 | 1 {
  const found = read(value) ?? 0;
  return found > 0 ? 1 : found < 0 ? -1 : 0;
}

/** Any value of an answer, by its unit. Without a unit a text stays as it is, a whole number of
 *  1900 to 2100 is a year, and a day is written as a day. */
export function figure(value: Value | undefined, unit = ""): string {
  if (value === null || value === undefined) return NOT_KNOWN;
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (!unit && typeof value === "string") return DAY.test(value) ? day(value) : MOMENT.test(value) ? moment(value) : value;
  if (!unit && Number.isInteger(value) && Number(value) >= 1900 && Number(value) <= 2100) return String(value);
  // "no limit" is no amount: a currency behind it would be wrong.
  if (read(value) === null) return typeof value === "string" && !isNotANumber(value) ? (/(?:^|\s)(?:INR|USD|%)$/.test(unit) ? value : `${value} ${unit}`.trim()) : NOT_KNOWN;
  if (unit === "INR" || unit === "USD") return money(value, unit);
  // "crore INR" is ₹428.45 crore.
  if (unit.endsWith(" INR")) return `${money(value)} ${unit.slice(0, -4)}`;
  if (ONES.includes(unit) && Math.abs(Number(value)) === 1) return number(value, unit.slice(0, -1));
  return unit === "%" ? percent(value) : number(value, unit);
}

const isNotANumber = (text: string) => /^\s*[-+]?(nan|inf|infinity)\s*$/i.test(text);

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** 24 Dec 2026. A day has no time zone: it never shifts. A moment gives its day in India. */
export function day(value: string | null | undefined): string {
  if (!value) return NOT_KNOWN;
  const text = DAY.test(value) ? value : MOMENT.test(value) ? inIndia(value).slice(0, 10) : "";
  const [year, month, date] = text.split("-");
  const name = MONTHS[Number(month) - 1];
  return name ? `${Number(date)} ${name} ${year}` : value;
}

/** 24 Dec 2026, 06:42, in India. */
export function moment(value: string | null | undefined): string {
  if (!value) return NOT_KNOWN;
  return MOMENT.test(value) ? `${day(value)}, ${time(value)}` : day(value);
}

/** 06:42, in India. */
export function time(value: string): string {
  return MOMENT.test(value) ? inIndia(value).slice(11, 16) : value;
}

/** A moment without a zone is India's already, as on the server. */
function inIndia(value: string): string {
  if (!/(Z|[+-]\d{2}:?\d{2})$/.test(value)) return value.replace(" ", "T");
  const at = new Date(value);
  return Number.isNaN(at.valueOf()) ? value : at.toLocaleString("sv-SE", { timeZone: INDIA }).replace(" ", "T");
}
