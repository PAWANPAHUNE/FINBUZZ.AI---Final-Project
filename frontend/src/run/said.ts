// The values that a yes covers, as a person reads them: rows as a table and the rest by name. The
// same as web/said.py; `said.cases.json` was made by it. Nothing that is there is left out, and a
// sign that hides is shown by its number: what looks different here from what is saved would make
// the yes worth nothing.

export type Said = { name: string } & (
  | { text: string } | { lines: string[] } | { inside: Said[] } | { columns: string[]; rows: string[][] }
);

/** What a person should read before the rest. */
const FIRST = "look_again";
/** Signs that nobody sees, or that turn the reading direction (services/words.py). */
const HIDING = /(?![\n\t ])[\p{Cc}\p{Cf}\p{Cn}\p{Co}\p{Cs}\p{Zl}\p{Zp}\p{Zs}]|[\u034f\u115f\u1160\u17b4\u17b5\u2800\u3164\uffa0\ufe00-\ufe0f\u{e0100}-\u{e01ef}]/gu;

const numbered = (sign: string) => `[U+${sign.codePointAt(0)!.toString(16).toUpperCase().padStart(4, "0")}]`;

export function exact(value: unknown): string {
  return String(value).replaceAll("\r\n", "\n").split("\n").map((l) => l.replace(HIDING, numbered).replaceAll("\t", "[U+0009]")).join("↵ ");
}

type Held = Record<string, unknown>;
const isHeld = (v: unknown): v is Held => typeof v === "object" && v !== null && !Array.isArray(v);
const isEmpty = (v: unknown) => v === null || v === undefined || v === "" || (Array.isArray(v) && !v.length) || (isHeld(v) && !Object.keys(v).length);
const spaced = (name: string) => exact(name.replaceAll("_", " "));

/** Each value with its name. Inside a record a value that is not given is left out. */
export function saidOf(given: Held, whole = true): Said[] {
  return Object.keys(given)
    .sort((a, b) => Number(a !== FIRST) - Number(b !== FIRST))
    .filter((n) => whole || !isEmpty(given[n]))
    .map((n) => ({ name: spaced(n), ...one(given[n]) }));
}

function one(value: unknown) {
  if (isHeld(value) && !isEmpty(value)) return { inside: saidOf(value, false) };
  if (Array.isArray(value) && value.length) return value.every(isHeld) ? table(value) : { lines: value.map(text) };
  return { text: text(value) };
}

function table(rows: Held[]) {
  const names = [...new Set(rows.flatMap((r) => Object.keys(r).filter((n) => !isEmpty(r[n]))))];
  return { columns: names.map(spaced), rows: rows.map((r) => names.map((n) => text(r[n]))) };
}

function text(value: unknown): string {
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (Array.isArray(value)) return value.length ? value.map(text).join("; ") : "none";
  if (isEmpty(value)) return "";
  if (isHeld(value)) return Object.entries(value).filter(([, v]) => !isEmpty(v)).map(([k, v]) => `${spaced(k)} ${text(v)}`).join(", ");
  return exact(value);
}
