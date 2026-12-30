// The answer of an agent, laid out like a sheet of accounts. No word is added, moved or left out:
// a line "Name: figure" becomes a row, and what follows the last figures stands beside them.
import { isHeading } from "./verdict";

export type Part = { text: string } | { rows: { name: string; value: string; is: "gain" | "loss" | "" }[] };

const ROW = /^\s*[-*•]\s+(.{2,60}?):(?:\*\*)?\s+(\S.*)$/;
const MARKS = /\s*\[[^\]]*\]/g, MOST_VALUE = 32;

function rowOf(line: string) {
  const [, label, value] = ROW.exec(line) ?? [];
  if (!label || !value) return null;
  const bare = value.replace(MARKS, "").replace(/\*\*/g, "").trim();
  if (bare.length > MOST_VALUE || !/^[-−+]?[₹$€]?\s?\d/.test(bare)) return null;
  const name = label.replace(/\*\*/g, "");
  return { name, value: value.replace(/\*\*/g, ""), is: /^[-−]/.test(bare) ? "loss" as const : /\b(gain|profit)\b/i.test(name) && !/\bloss\b/i.test(name) ? "gain" as const : "" as const };
}

/** `figures`: down to the last row or table. `beside`: what is written after it. */
export function sheetOf(text: string): { figures: Part[]; beside: Part[] } {
  const sections: string[][] = [[]];
  for (const line of text.split("\n")) {
    if (isHeading(line) && line.trim()) sections.push([]);
    sections.at(-1)!.push(line);
  }
  const has = sections.map((s) => s.some((l) => rowOf(l) !== null || /^\s*\|/.test(l))), end = has.lastIndexOf(true) + 1;
  const parts = (of: string[][]) => partsOf(of.flat());
  return end ? { figures: parts(sections.slice(0, end)), beside: parts(sections.slice(end)) } : { figures: [], beside: parts(sections) };
}

function partsOf(lines: string[]): Part[] {
  const made: Part[] = [];
  for (const line of lines) {
    const row = rowOf(line), last = made.at(-1);
    if (row) { if (last && "rows" in last) last.rows.push(row); else made.push({ rows: [row] }); }
    else if (last && "text" in last) last.text += `\n${line}`;
    else made.push({ text: line });
  }
  return made.filter((p) => "rows" in p || p.text.trim());
}
