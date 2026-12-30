import type { Answer, Table, Value } from "../../api/types";
import { change, day, direction, money, NOT_KNOWN, percent } from "../../lib/figures";

export const SPANS = ["1 week", "1 month", "3 months", "6 months", "1 year"] as const;
export type Span = (typeof SPANS)[number];

/** `apart` is a place in the picture: how far over (+) or under (-) the Nifty 50. Never shown. */
export interface Move { apart: number | null; shown: string; value: Value }
export interface Sector { name: string; spans: Record<Span, Move>; ahead: string; rising: string }

type Row = Record<string, Value>;
const MAIN = "3 months";
const NIFTY = /^Nifty 50\b/;

export const num = (value: unknown): number | null =>
  value === null || value === undefined || value === "" || typeof value === "boolean" || !Number.isFinite(Number(value)) ? null : Number(value);

const tableOf = (a: Answer | undefined, has: string): Table | undefined => a?.tables?.find((t) => t.columns.includes(has));
const rowsOf = (t: Table | undefined): Row[] => (t?.rows ?? []).map((r) => Object.fromEntries(t!.columns.map((c, i) => [c, r[i] ?? null])));
const factOf = (a: Answer | undefined, label: string) => a?.facts?.find((f) => f.label === label);
const plain = (name: unknown) => String(name ?? "").replace(/^Nifty /, "");

/** gained 8.40%, lost 1.70%, did not move. The figure is the answer's own, without its sign. */
export function moved(value: Value | undefined): string {
  const found = num(value);
  if (found === null) return `moved by an amount that is ${NOT_KNOWN}`;
  const way = direction(value);
  return way === 0 ? "did not move" : `${way > 0 ? "gained" : "lost"} ${percent(Math.abs(found))}`;
}

export function readSectors(answer: Answer, more: Record<string, Answer> = {}) {
  const source = [answer, more["sectors.rotation"]].find((a) => tableOf(a, "Sector") && tableOf(a, MAIN));
  const rows = rowsOf(tableOf(source, MAIN));
  const own = rows.find((r) => NIFTY.test(String(r.Sector)));
  const nifty = each((span) => ({ shown: change(own?.[span], "%"), value: own?.[span] ?? null }));

  const sectors = rows.filter((r) => r !== own).map((r): Sector => ({
    name: plain(r.Sector),
    ahead: change(r["Ahead of the Nifty 50 over 3 months"], "%"),
    rising: percent(r["Shares in an uptrend"]),
    spans: each((span) => {
      const at = num(r[span]), base = num(nifty[span].value);
      const given = span === MAIN ? num(r["Ahead of the Nifty 50 over 3 months"]) : null;
      return { shown: change(r[span], "%"), value: r[span] ?? null, apart: given ?? (at === null || base === null ? null : at - base) };
    }),
  }));

  // Coming: behind over three months, ahead over the last month and the last week. Fading: the reverse.
  const turned = (way: 1 | -1) => sectors
    .filter((s) => over(s, MAIN, -way) && over(s, "1 month", way) && over(s, "1 week", way))
    .sort((a, b) => way * (b.spans["1 month"].apart! - a.spans["1 month"].apart!))
    .map((s) => s.name);
  const missing = source?.notes?.find((n) => n.startsWith("Without three months of prices"))?.split(": ")[1];

  return {
    day: day(source?.as_of),
    sectors,
    nifty,
    ends: each((span) => {
      const known = sectors.filter((s) => s.spans[span].apart !== null).sort((a, b) => b.spans[span].apart! - a.spans[span].apart!);
      return { first: known[0]?.name ?? "", last: known.at(-1)?.name ?? "" };
    }),
    leads: plain(factOf(source, "Strongest sector over 3 months")?.value),
    behind: plain(factOf(source, "Weakest sector over 3 months")?.value),
    coming: turned(1),
    fading: turned(-1),
    unranked: missing ? missing.replace(/\.$/, "").split(", ").map(plain) : [],
    funds: readFunds(more["sectors.flows"]),
    themes: readThemes(more["sectors.themes"]),
  };
}

export type SectorsView = ReturnType<typeof readSectors>;

export const WORDS: Record<Span, string> = { "1 week": "one week", "1 month": "one month", "3 months": "three months", "6 months": "six months", "1 year": "one year" };

/** What the picture means, in one short sentence without a figure. */
export function verdict(view: SectorsView, span: Span): string {
  if (span !== MAIN) return `Over ${WORDS[span]} ${view.ends[span].first} leads, ${view.ends[span].last} falls behind.`;
  const [one, two] = view.coming;
  const back = !one ? "and no other has turned" : two ? `${one} and ${two} beat the market lately` : `${one} beats the market lately`;
  return `${view.leads} leads, ${view.behind} falls behind, ${back}.`;
}

/** The one large figure: the move of the sector that was pressed, or of the one that leads. */
export function saysOf(view: SectorsView, span: Span, picked: string): { figure: string; under: string; verdict: string } {
  const name = picked || (span === MAIN ? view.leads : view.ends[span].first), one = view.sectors.find((s) => s.name === name)?.spans[span];
  const than = one?.apart == null ? "" : one.apart > 0 ? ", better than the market" : one.apart < 0 ? ", worse than the market" : ", like the market";
  return {
    figure: one?.shown ?? "", under: `${name}, over ${WORDS[span]}`,
    verdict: picked ? `${name} ${moved(one?.value)}${than}.` : verdict(view, span),
  };
}

const each = <T>(make: (span: Span) => T) => Object.fromEntries(SPANS.map((s) => [s, make(s)])) as Record<Span, T>;
const over = (s: Sector, span: Span, way: number) => s.spans[span].apart !== null && s.spans[span].apart! * way > 0;

function readFunds(a: Answer | undefined) {
  const last = num(factOf(a, "Foreign funds, last day")?.value), month = num(factOf(a, "Foreign funds, 21 days")?.value);
  if (last === null) return null;
  return {
    last: `${money(Math.abs(last))} crore`, bought: last > 0, day: day(String(factOf(a, "Foreign funds, that day")?.value ?? "")),
    month: month === null ? NOT_KNOWN : `${money(Math.abs(month))} crore`, monthBought: (month ?? 0) > 0,
  };
}

function readThemes(a: Answer | undefined) {
  const rows = rowsOf(tableOf(a, "Move of all spans"));
  if (!rows.length) return null;
  const by = (word: string, way: number) => rows.filter((r) => r.Direction === word)
    .sort((x, y) => way * (Number(y["Move of all spans"]) - Number(x["Move of all spans"])))
    .map((r) => ({ name: String(r.Theme), shown: change(r["Move of all spans"], "%") }));
  return { rising: by("rising", 1), falling: by("falling", -1) };
}
