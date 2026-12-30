// The one line of an answer that stands over the picture. It is never written anew: it is the line
// in which the main figure stands, or the first full line, without the signs of its layout.
import type { AnswerRef } from "../run/harness";

const MOST_WORDS = 22;

/** Bold, lists, tables and the marks of steps are for the whole answer. */
function plain(line: string): string {
  const cells = line.trim().startsWith("|") ? line.split("|").map((c) => c.trim()).filter(Boolean) : [];
  return (cells.length ? `${cells[0]}: ${cells.slice(1).join(", ")}` : line)
    .replace(/^\s*(?:(?:[-*•>]|#+)\s+)+/, "").replace(/\s*\[[^\]]*\]/g, "").replace(/\*\*|__|`/g, "").replace(/\s+/g, " ").trim();
}

/** Bold alone in its line, unless it is a whole sentence. */
export const isHeading = (line: string) => /^\s*(#|\*\*[^*]*[^*.!?]\*\*[:\s]*(\[[^\]]*\]\s*)*$)/.test(line) || /:\s*(\*\*)?\s*$/.test(line);

export function verdictOf(text: string, main: AnswerRef | null): string {
  if (!text) return "";
  if (!main) return shorten(plain(text.split("\n").find((l) => l.trim() && !isHeading(l)) ?? ""), "");
  const from = text.lastIndexOf("\n", main.start - 1) + 1, to = text.indexOf("\n", main.start);
  return shorten(plain(text.slice(from, to < 0 ? undefined : to)), text.slice(main.start, main.end));
}

/** Only the sentence with the figure when the line holds several. */
function shorten(line: string, figure: string): string {
  if (line.split(" ").length <= MOST_WORDS) return line;
  const all = line.split(/(?<=[.!?])\s+(?=[A-Z“"₹])/);
  return all.find((s) => figure && s.includes(figure)) ?? all[0]!;
}
