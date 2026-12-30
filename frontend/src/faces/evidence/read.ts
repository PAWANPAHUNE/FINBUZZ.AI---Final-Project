import type { Answer, Table } from "../../api/types";
import { day, figure } from "../../lib/figures";

interface Found { page?: number | string; printed?: string; title?: string; section?: string; text?: string; ref?: string }
interface Source { number: number; shown: string; line: string; known: { place?: string; called?: string; period?: string } | null }
interface Cell { page: string; table: number; row: number; column: number }

/** One figure or one passage, and where it stands. */
export interface Item {
  state: "wrong" | "proven" | "open" | "found" | "near";
  /** The one large figure, the few words under it, and what it means. */
  figure: string;
  under: string;
  verdict: string;
  /** The page the paper is opened at. */
  page: string | null;
  title: string;
  section: string;
  /** What the text of the person says, as it stands there. */
  said: string | null;
  cells: Cell[];
  /** The words that were found on this page. */
  lines: string[];
}
/** A piece of the text at the left. With an item it is a figure, and a thread leads from it. */
export interface Word { text: string; item: number | null }

const NUMBERS = ["no", "one", "two", "three", "four", "five", "six"];
const PLACE = /page (\d+), table (\d+), row (\d+), column (\d+)/;
const tableOf = (answer: Answer | undefined, title: string): Table | undefined => answer?.tables?.find((t) => t.title === title);
const dated = (title: string) => title.replace(/\d{4}-\d{2}-\d{2}/g, (d) => day(d));
const inRupees = (text: string) => text.replace(/^(?:INR|Rs\.?) /, "₹");
const minus = (text: string) => text.replace(/^-(?=\d)/, "−");

function cellsOf(place: string): Cell[] {
  const at = PLACE.exec(place);
  return at ? [{ page: at[1]!, table: Number(at[2]), row: Number(at[3]), column: Number(at[4]) }] : [];
}

/** What stands on one page of one filing stands on one sheet. */
function filingItems(found: Found[]): Item[] {
  const pages = new Map<string, Found[]>();
  for (const f of found) {
    const key = `${f.title} ${f.page}`;
    pages.set(key, [...(pages.get(key) ?? []), f]);
  }
  return [...pages.values()].map((all) => {
    const direct = all.filter((f) => !f.ref?.startsWith("evidence:")), first = direct[0] ?? all[0]!, near = !direct.length;
    const page = first.page ? figure(first.page, "") : null, printed = all.find((f) => f.printed)?.printed;
    return {
      state: near ? "near" : "found",
      figure: page ? `Page ${page}` : "",
      under: printed && printed !== page ? `printed as ${printed}` : "",
      verdict: near ? "Only near in meaning. Read it before you rely on it." : "The filing itself says this.",
      page,
      title: dated(first.title ?? ""),
      section: (first.section ?? "").split(" › ").pop()!.replace(/\s*\[●\]/g, "").trim(),
      said: null,
      cells: [],
      lines: [...new Set((near ? all : direct).map((f) => f.text ?? "").filter(Boolean))],
    };
  });
}

function checkedItems(rows: Table["rows"], closest: Table["rows"]): Item[] {
  return rows.map((r) => {
    const said = String(r[0]), why = String(r[3] ?? "");
    const state = String(r[2]).startsWith("differs") ? "wrong" : r[2] === "proven" ? "proven" : "open";
    // An amount that could not be checked, or is false without a figure to set against it, is set beside
    // the closest one. A bare count is not.
    const has = /the file has (.+?) \(/.exec(why)?.[1];
    const near = (state === "open" || (state === "wrong" && !has)) && /₹|Rs|INR|crore|lakh|%/.test(said) ? closest.find((c) => c[0] === said) : undefined;
    const cells = cellsOf(near ? String(near[5]) : why), page = cells[0]?.page ?? /page (\d+)/.exec(why)?.[1] ?? null;
    return {
      state, page, said, cells, title: "Your file", section: "",
      figure: near ? inRupees(String(near[1])) : state === "wrong" && has ? inRupees(has) : said,
      under: !page ? "" : near && state === "wrong" ? `${String(near[2])} ${String(near[3])}, in your file, page ${page}` : `${near ? "closest " : ""}in your file, page ${page}`,
      verdict: state === "wrong" ? (has ? `Your file says this, not ${said}.` : near ? `Your file does not say ${said}.` : "Your file does not say this.")
        : state === "proven" ? "Your file says the same." : why && why.split(" ").length < 11 ? `Compare it yourself: ${why}.` : "This could not be checked against your file.",
      lines: r[1] === "quote" && state === "proven" ? [said.replace(/^["“]|["”]$/g, "")] : [],
    };
  });
}

function toldItems(sources: Source[]): Item[] {
  return sources.map(({ shown, line, known }) => {
    // A figure of the file stands in one cell. One that was worked out leads to all it came from.
    const from = known ? [known] : [...new Set([...line.slice(line.indexOf(":") + 1).matchAll(/\[(\d+)\]/g)].map((m) => Number(m[1])))]
      .flatMap((n) => sources.find((s) => s.number === n)?.known ?? []);
    const cells = from.flatMap((k) => cellsOf(k.place ?? "")), page = cells[0]?.page ?? null;
    const periods = [...new Set(from.map((k) => k.period).filter(Boolean))].sort();
    const called = from[0]?.called ?? "";
    return {
      state: known ? "proven" : "found", page, cells, title: "Your file", section: "", said: null, lines: [],
      figure: minus(shown),
      under: known ? (page ? `in your file, page ${page}` : "in your file") : from.length ? `worked out from ${NUMBERS[from.length] ?? from.length} figures of your file` : "worked out by Finbuzz",
      verdict: called ? `${[called, periods.join(" to ")].filter(Boolean).join(", ")}.` : "Its place in your file is not known.",
    };
  });
}

/** The person's text, cut so that each figure is a word of its own. Sentences without one are left out. */
function wordsOf(sentences: string[], items: Item[]): Word[] {
  const left = new Set(items.keys()), all: Word[] = [];
  for (const sentence of sentences) {
    const here = [...left].map((i) => ({ i, at: sentence.indexOf(items[i]!.said!), long: items[i]!.said!.length })).filter((f) => f.at >= 0).sort((a, b) => a.at - b.at || b.long - a.long);
    if (!here.length) continue;
    let from = 0;
    if (all.length) all.push({ text: " ", item: null });
    for (const { i, at, long } of here) {
      if (at < from) continue;
      if (at > from) all.push({ text: sentence.slice(from, at), item: null });
      all.push({ text: sentence.slice(at, at + long), item: i });
      left.delete(i);
      from = at + long;
    }
    if (from < sentence.length) all.push({ text: sentence.slice(from), item: null });
  }
  return all;
}

/** The answer of a model: "₹88.9 crore [3]" is one word that leads to source 3. */
function wordsTold(text: string, sources: Source[]): Word[] {
  const all: Word[] = [], clean = text.replace(/\s*\[Check:[^\]]*\]/g, "");
  let from = 0;
  for (const m of clean.matchAll(/\s*\[(\d+)\]/g)) {
    const i = sources.findIndex((s) => s.number === Number(m[1])), shown = sources[i]?.shown ?? "", before = clean.slice(from, m.index);
    const stands = !!shown && before.endsWith(shown);
    all.push({ text: stands ? before.slice(0, -shown.length) : before, item: null });
    if (stands) all.push({ text: minus(shown), item: i });
    from = m.index + m[0].length;
  }
  all.push({ text: clean.slice(from), item: null });
  return all.filter((w) => w.text);
}

export function readEvidence(answer: Answer) {
  const found = answer.data?.found as Found[] | undefined, told = answer.data?.filled as { text: string; marks?: string[]; sources: Source[] } | undefined;
  const items = found?.length ? filingItems(found) : told ? toldItems(told.sources) : checkedItems(tableOf(answer, "What was checked")?.rows ?? [], tableOf(answer, "Closest figures in the file, to compare")?.rows ?? []);
  const sentences = tableOf(answer, "Sentence by sentence")?.rows.map((r) => String(r[0])) ?? [];
  return {
    kind: found?.length ? ("filing" as const) : told ? ("told" as const) : ("text" as const),
    items,
    words: told ? wordsTold(told.text, told.sources) : found?.length ? [] : wordsOf(sentences, items),
    /** The first to show: a figure that differs matters most. */
    start: Math.max(0, items.findIndex((i) => i.state === "wrong")),
    warn: told?.marks?.length ? "The figures are proven, the words around them are not." : "",
  };
}
export type Evidence = ReturnType<typeof readEvidence>;

export interface Sheet {
  lines: { text: string; lit: boolean; heading: boolean }[];
  tables: { id: number; rows: { row: number; cells: string[] }[] }[];
  /** "table.row.column" of each cell that carries the figure. */
  lit: string[];
  madeUp: boolean;
}
const same = (text: string) => text.replace(/\s+/g, " ").trim().toLowerCase();

/** The page as paper: only what was read of it. `file` is the answer of files.read. */
export function sheetOf(item: Item, file: Answer | undefined): Sheet {
  const text = tableOf(file, "Text")?.rows ?? [], here = (r: Table["rows"][number] | undefined) => String(r?.[0]) === item.page;
  const lines = text.filter(here).map((r) => ({ text: String(r[2]), heading: r[1] === "heading", lit: item.lines.some((l) => same(String(r[2])).includes(same(l))) }));
  return {
    lines: lines.length || item.said ? lines : item.lines.map((l) => ({ text: l, lit: true, heading: false })),
    tables: (file?.tables ?? []).filter((t) => t.title === "Cells" && here(t.rows[0])).map((t, n) => ({
      id: n + 1, rows: t.rows.map((r) => ({ row: Number(r[1]), cells: r.slice(2).map((c) => String(c ?? "")) })),
    })),
    lit: item.cells.filter((c) => c.page === item.page).map((c) => `${c.table}.${c.row}.${c.column}`),
    madeUp: text.some((r) => String(r[2]).includes("does not exist")),
  };
}

/** The passage with its page, as a reason in the journal. */
export const reasonOf = (item: Item, file = item.title) =>
  `${item.lines[0] ? (/^[“"]/.test(item.lines[0]) ? item.lines[0] : `“${item.lines[0]}”`) : item.figure}${item.page ? ` (${file}, page ${item.page})` : ""}`;
