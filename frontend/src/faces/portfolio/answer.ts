// Finding things in an answer by their names, never by their place. Used by several faces.
import type { Answer, Table, Value } from "../../api/types";

export type Row = Record<string, Value>;

export const fact = (a: Answer | undefined, label: string) => a?.facts?.find((f) => f.label === label);
export const table = (a: Answer | undefined, title: string): Table | undefined =>
  a?.tables?.find((t) => t.title === title);

export function rows(a: Answer | undefined, title: string): Row[] {
  const found = table(a, title);
  return (found?.rows ?? []).map((r) => Object.fromEntries(found!.columns.map((c, i) => [c, r[i] ?? null])));
}

/** Only for places and sizes on screen, and for matching. A shown figure goes through lib/figures. */
export function num(value: unknown): number | null {
  if (value === null || value === undefined || value === "" || typeof value === "boolean") return null;
  const found = Number(value);
  return Number.isFinite(found) ? found : null;
}

export const text = (value: unknown): string => (typeof value === "string" ? value : "");

/** The answer says itself that the broker's own fee is not in its charges. */
export const noBrokerage = (a: Answer): boolean =>
  a.reason_code === "charges_missing"
  || Boolean((a.data?.missing as string[] | undefined)?.includes("brokerage"))
  || Boolean(a.notes?.some((n) => n.startsWith("Brokerage is counted as zero")));
