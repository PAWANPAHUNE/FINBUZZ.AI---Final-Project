// What stands in the boxes of a form, as text. The server reads the figures (web/typed.py); this
// file only groups digits, takes a paste apart and puts rows together. It never changes a value.
import type { Field, Value } from "../api/types";

export type Sent = Record<string, string>;

/** Every box that is sent, also those inside a group. */
export function leaves(fields: Field[]): Field[] {
  return fields.flatMap((f) => {
    const inside = [...(f.fields ?? []), ...(f.cards ?? []).flat()];
    return inside.length || ["boxes", "cards", "rules", "several"].includes(f.widget) ? leaves(inside) : [f];
  });
}

export const asText = (v: unknown): string => (v === null || v === undefined ? "" : String(v));

/** What the boxes start with. A tick is "on" or "". */
export function started(fields: Field[]): Sent {
  return Object.fromEntries(leaves(fields).map((f) => [f.path, f.widget === "tick" ? (f.start === true || f.start === "on" ? "on" : "") : asText(f.start)]));
}

/** The values of a run, as the text a person would have typed for them. `schema`: that of the service;
 *  it knows the order in which the parts of a line stand. */
export function typedFrom(fields: Field[], given: Record<string, unknown>, schema?: Record<string, unknown>): Sent {
  const sent: Sent = {};
  const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
  const put = (shown: Field[], held: Record<string, unknown>) => {
    for (const f of shown) {
      const value = held[f.name];
      const list = Array.isArray(value) ? value : [];
      if (f.widget === "several") for (const one of f.fields ?? []) sent[one.path] = list.includes(one.name) ? "on" : "";
      else if (f.widget === "rules") {
        for (const rule of f.fields ?? []) put(rule.fields ?? [], (list as Record<string, unknown>[]).find((r) => r.rule === rule.name) ?? {});
      } else if (f.widget === "boxes") put(f.fields ?? [], isRecord(value) ? value : {});
      else if (f.widget === "cards") (f.cards ?? []).forEach((card, n) => put(card, isRecord(list[n]) ? list[n] : {}));
      else if (f.widget === "rows") {
        const columns = f.columns ?? [];
        sent[f.path] = rowsText((list as Record<string, unknown>[]).map((r) => columns.map((c) => cellText(r[c.name]))), columns);
      } else if (f.widget === "tick") sent[f.path] = value === true ? "on" : "";
      else if (f.widget === "list" || f.widget === "lines") sent[f.path] = list.join("\n");
      else if (f.widget === "long" && Array.isArray(value)) sent[f.path] = list.map((one) => (isRecord(one) ? lineOf(one, f, schema) : asText(one))).join("\n");
      else if (f.widget === "json") sent[f.path] = value === null || value === undefined ? "" : JSON.stringify(value);
      else sent[f.path] = asText(value);
    }
  };
  put(fields, given);
  return sent;
}

interface Shape { properties?: Record<string, { items?: { $ref?: string } }>; $defs?: Record<string, { required?: string[]; properties?: Record<string, unknown> }> }

/** One record of a box that takes a line for each (services/rows.py): the first places in the order of
 *  the service, what comes after them with its name. */
function lineOf(record: Record<string, unknown>, field: Field, schema: Shape = {}): string {
  const model = schema.$defs?.[schema.properties?.[field.name]?.items?.$ref?.split("/").at(-1) ?? ""];
  const names = Object.keys(model?.properties ?? record);
  const shown = Math.max(model?.required?.length ?? names.length, ...asText(field.example).split("\n").map((l) => l.split(",").length));
  const cells = names.slice(0, shown).map((n) => cellText(record[n]));
  while (cells.length && !cells.at(-1)) cells.pop();
  const named = names.slice(shown).filter((n) => cellText(record[n])).map((n) => `${n.replaceAll("_", " ")}: ${cellText(record[n])}`);
  const all = [...cells, ...named];
  return all.join(all.some((c) => c.includes(",")) ? " | " : ", ");
}

const cellText = (v: unknown) => (Array.isArray(v) ? v.join("; ") : typeof v === "boolean" ? (v ? "yes" : "no") : asText(v));

// ---------- Figures ----------

const PLAIN = /^([-+]?)(\d+)(\.\d*)?$/;

/** 1500000 is 15,00,000, or 1,500,000 outside India. 1900 to 2100 may be a year and stays. */
export function grouped(text: string, western = false): string {
  const found = PLAIN.exec(text);
  if (!found) return text;
  const [, sign = "", whole = "", part = ""] = found;
  if (whole.length < 4 || (whole.length === 4 && Number(whole) >= 1900 && Number(whole) <= 2100) || whole.startsWith("0")) return text;
  const head = whole.slice(0, -3);
  const shown = western ? whole.replace(/(?<=\d)(?=(\d{3})+$)/g, ",") : `${head.replace(/(?<=\d)(?=(\d\d)+$)/g, ",")},${whole.slice(-3)}`;
  return `${sign}${shown}${part}`;
}

/** The box after a key was pressed. A comma that the person typed or pasted is theirs: then nothing
 *  is moved, and the server says whether 1,5 is a number. `pasted`: the change came from outside. */
export function regrouped(before: string, now: string, western = false, pasted = false): string {
  const commas = (t: string) => t.split(",").length - 1;
  if (pasted && commas(now) > 0) {
    let head = 0, tail = 0;
    while (head < before.length && before[head] === now[head]) head++;
    while (tail < before.length - head && before.at(-1 - tail) === now.at(-1 - tail)) tail++;
    // Only digits put between what stood there may be grouped with it.
    if (head + tail < before.length || now.slice(head, now.length - tail).includes(",")) return now;
  }
  const ours = before === grouped(before.replaceAll(",", ""), western);
  return ours && commas(now) <= commas(before) ? grouped(now.replaceAll(",", ""), western) : now;
}

/** The plain number, when every comma is one of a whole grouping. Else the text as it was typed. */
export function ungrouped(text: string): string {
  const bare = text.trim().replaceAll(",", "");
  return text.trim() === grouped(bare) || text.trim() === grouped(bare, true) ? bare : text;
}

// ---------- Rows ----------

const plain = (name: string) => name.trim().toLowerCase().replaceAll("_", " ").replace(/[.:]/g, "").replace(/\s+/g, " ");

/** Heads that Indian brokers write over these columns. */
const ALSO: Record<string, string[]> = {
  symbol: ["instrument", "trading symbol", "tradingsymbol", "stock symbol", "scrip", "ticker"],
  quantity: ["qty", "quantity available", "net qty", "shares"],
  average_cost: ["avg cost", "average price", "avg price", "buy average", "buy avg", "average buy price"],
  price: ["ltp", "last price", "closing price", "current price"],
  day: ["date", "trade date"],
  side: ["trade type", "type", "buy/sell"],
  name: ["company", "company name", "stock name"],
};

export interface Pasted {
  rows: string[][];
  /** Heads or cells that no column of the form takes. */
  left: string[];
  /** The first line named the columns. */
  headed: boolean;
  /** The columns that the paste holds: an empty cell in them is empty, not left as it was. */
  covers: number[];
}

/** Cells from a spreadsheet, a CSV file or a table with |, in the columns of the form. Null: it is
 *  one plain text, so the browser may put it in the box itself. */
export function pasted(text: string, columns: Field[], at = 0): Pasted | null {
  const lines = text.replace(/\r\n?/g, "\n").replace(/\n+$/, "");
  const tabs = lines.includes("\t"), bars = !tabs && lines.includes("|");
  const place = (head: string) => columns.findIndex((c) => [c.name, c.label, ...(ALSO[c.name] ?? [])].some((n) => plain(n) === plain(head)));
  const take = (rows: string[][]): Pasted => {
    const [first = [], ...rest] = rows;
    // Two heads for one column, such as "Price" and "LTP": the first counts, the other is named as left.
    const places = first.map(place).map((p, n, all) => (all.indexOf(p) === n ? p : -1));
    const used = places.filter((p) => p >= 0);
    // Two known names are a line of heads, whatever stands beside them ("52W High").
    const headed = used.length > 1 || (used.length === 1 && !first.some((c) => /\d/.test(c) && place(c) < 0));
    const left = new Set<string>();
    const made = (headed ? rest : rows).map((cells) => {
      const row = columns.map(() => "");
      cells.forEach((cell, n) => {
        const to = headed ? places[n] ?? -1 : at + n;
        if (to >= 0 && to < columns.length) row[to] = cell.trim();
        else if (cell.trim()) left.add(headed && first[n] ? first[n].trim() : cell.trim());
      });
      return row;
    });
    // Under heads each line is a record, and an empty one is none. Without heads the cells are a piece
    // of a sheet, where an empty line keeps its place: else a price moves to another share.
    while (made.length && !made.at(-1)!.some(Boolean)) made.pop();
    const wide = Math.max(0, ...rows.map((r) => r.length));
    return {
      rows: headed ? made.filter((r) => r.some(Boolean)) : made, left: [...left], headed,
      covers: headed ? columns.map((_, k) => k) : columns.map((_, k) => k).filter((k) => k >= at && k < at + wide),
    };
  };
  if (tabs) return take(split(lines, "\t"));
  if (bars) return take(lines.split("\n").filter((l) => /[^|\s:-]/.test(l)).map((l) => l.trim().replace(/^\||\|$/g, "").split("|")));
  if (lines.includes(",") && lines.includes("\n")) {
    // A comma may stand inside a number, so only a file that names its columns is taken apart.
    const found = take(split(lines, ","));
    if (found.headed) return found;
  }
  return lines.includes("\n") ? take(lines.split("\n").map((l) => [l])) : null;
}

/** Lines and cells, where "a cell in quotes" may hold the sign itself or a new line. */
function split(text: string, sign: string): string[][] {
  const rows: string[][] = [[]];
  let cell = "", quoted = false;
  const close = () => { rows.at(-1)!.push(cell); cell = ""; };
  for (let n = 0; n < text.length; n++) {
    const c = text[n]!;
    if (quoted) {
      if (c !== '"') cell += c;
      else if (text[n + 1] === '"') { cell += '"'; n++; }
      else quoted = false;
    } else if (c === '"' && !cell) quoted = true;
    else if (c === sign) close();
    else if (c === "\n") { close(); rows.push([]); }
    else cell += c;
  }
  close();
  return rows;
}

export const isFilled = (row: string[]) => row.some((c) => c.trim());

/** The rows as the server reads them: a frame of | keeps an empty first or last cell. */
export function rowsText(rows: string[][], columns: Field[]): string {
  const filled = rows.filter(isFilled);
  if (!filled.length) return "";
  const line = (cells: string[]) => `| ${cells.map((c) => c.replace(/\s+/g, " ").trim()).join(" | ")} |`;
  return [line(columns.map((c) => c.label)), ...filled.map(line)].join("\n");
}

/** The other way round, for rows that the server or an example put in the box. */
export function rowsOf(text: string, columns: Field[]): string[][] {
  return text.trim() ? pasted(`${text}\n`, columns)?.rows.filter(isFilled) ?? [] : [];
}

const COUNTRY: Record<string, string> = { IN: "India", US: "the US" };

/** A choice in words: TRADING_ALLOWED is for programs. */
export function spoken(option: Value | undefined): string {
  if (typeof option === "boolean") return option ? "Yes" : "No";
  const text = asText(option);
  if (COUNTRY[text]) return COUNTRY[text];
  return /^[A-Z]{2,}(_[A-Z]{2,})+$/.test(text) ? text[0] + text.slice(1).toLowerCase().replaceAll("_", " ") : text.replaceAll("_", " ");
}
