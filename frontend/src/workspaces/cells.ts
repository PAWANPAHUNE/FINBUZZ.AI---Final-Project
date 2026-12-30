import type { Answer, Fact, Table, Value } from "../api/types";

export type Row = Record<string, Value>;

export const tableOf = (answer: Answer | null | undefined, title: string): Table | undefined => answer?.tables.find((t) => t.title === title);

const named = (table: Table): Row[] => table.rows.map((r) => Object.fromEntries(table.columns.map((c, n) => [c, r[n] ?? null])));

/** The rows of one table of an answer, by the names of its columns. */
export function rowsOf(answer: Answer | null | undefined, title: string): Row[] {
  const table = tableOf(answer, title);
  return table ? named(table) : [];
}

/** The same for a service that gives a table of this name for each currency. */
export const tablesOf = (answer: Answer, title: string): Row[][] => answer.tables.filter((t) => t.title === title).map(named);

const COINS: Record<string, "INR" | "USD"> = { US: "USD" };
export const coinOf = (market: string | undefined) => COINS[market ?? ""] ?? "INR";

/** The amounts of these columns are money of the market of the answer. The service leaves the unit out. */
export const inMoney = (table: Table, columns: string[], market: string): Table =>
  ({ ...table, units: table.columns.map((c, n) => table.units[n] || (columns.includes(c) ? coinOf(market) : "")) });

export const factOf = (answer: Answer | null | undefined, label: string): Fact | undefined => answer?.facts.find((f) => f.label === label);

export const words = (value: Value | undefined): string => (typeof value === "string" ? value : "");

/** The table with only the rows that fit. Nothing in them is changed. */
export const only = (table: Table, fits: (row: Row) => boolean): Table =>
  ({ ...table, rows: table.rows.filter((r) => fits(Object.fromEntries(table.columns.map((c, n) => [c, r[n] ?? null])))) });
