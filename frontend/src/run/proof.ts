// Which step a figure in a written answer came from. In doubt there is no link: a link to the
// wrong step would be worse than none. What decides, in this order:
//   the mark right behind it: "₹500 [r2]";
//   the place the model itself took it from, which the saved step still holds: {{r2.0}};
//   that one result alone shows exactly this figure.
import type { Known, Value } from "../api/types";
import { figure } from "../lib/figures";
import { answerIn, argumentsOf, flat, keptOf, SLOT, slotValue, type Kept, type Line } from "./story";

export interface Proof {
  /** The figure as it is compared, to the results that show it. */
  figures: ReadonlyMap<string, ReadonlySet<string>>;
  /** The figure, to the results the model took it from. */
  taken: ReadonlyMap<string, ReadonlySet<string>>;
  known: ReadonlyMap<string, Known>;
  /** What the person wrote themselves needs no step. */
  own: ReadonlySet<string>;
  titles: ReadonlyMap<string, string>;
}

const FIGURE = /(?<![\p{L}\p{N}.,_-])[-\u2212+]?[₹$]?\d[\d,]*(?:\.\d+)?%?(?![\p{L}\p{N}_-]|[.,]\d)/gu;
const REF = "(?:h\\d+\\.)?r\\d+[a-h]?(?:\\.r?\\d+)*";
const MARK = new RegExp(`\\[(${REF}(?:\\s*,\\s*${REF})*)\\]`, "g");
/** Nothing but the end of the sentence's bold or its point may stand before the mark. */
const NEXT = new RegExp(`^[\\s*.,;:)]{0,4}\\[(${REF}(?:\\s*,\\s*${REF})*)\\]`);
const REMOVED = "[number without proof removed]";

/** ₹1,50,000.00 and 150000 are the same amount; 5% and 5 are not the same figure. */
export function bare(shown: string): string {
  const text = shown.replace(/[₹$,\s+]/g, "").replace("\u2212", "-");
  const share = text.endsWith("%") ? "%" : "";
  const found = Number(share ? text.slice(0, -1) : text);
  return Number.isFinite(found) ? `${found}${share}` : "";
}

const figuresIn = (text: string) => (text.match(FIGURE) ?? []).map(bare).filter(Boolean);

function add(to: Map<string, Set<string>>, one: string, ref: string): void {
  to.set(one, (to.get(one) ?? new Set()).add(ref));
}

/** `task`: the person's own words. `answer`: the text that will be shown. */
export function proofOf(lines: Line[], task: string, answer: string): Proof {
  const figures = new Map<string, Set<string>>(), known = new Map<string, Known>(), titles = new Map<string, string>();
  const kept = keptOf(lines);
  for (const line of flat(lines)) {
    if (!line.ref || line.state !== "done") continue;
    titles.set(line.ref, line.what);
    known.set(line.ref, line.step?.name === "calculate" ? sumKnown(line, kept) : line.kept?.answer.status ?? "ok");
    for (const one of line.kept ? figuresOf(line.kept) : figuresIn(line.came)) add(figures, one, line.ref);
  }
  return { figures, known, titles, taken: takenFrom(lines, kept, answer), own: new Set(figuresIn(task)) };
}

/** A sum of a partial figure is partial, whatever its record says. */
function sumKnown(line: Line, kept: ReadonlyMap<string, Kept>): Known {
  const from = [...String(line.step ? argumentsOf(line.step).expression ?? "" : "").matchAll(SLOT)].map((m) => kept.get(m[1]!)?.answer.status ?? "ok");
  const own = line.kept?.answer.status ?? "ok";
  return [own, ...from].includes("partial") ? "partial" : [own, ...from].includes("stale") ? "stale" : "ok";
}

/** The slots of the last answer, as long as each of their figures stands in the text no more often
 *  than there are slots for it. Otherwise one of them was written by hand, and nobody knows which. */
function takenFrom(lines: Line[], kept: ReadonlyMap<string, Kept>, answer: string): Map<string, Set<string>> {
  const last = lines.findLast((l) => l.step?.kind === "model" && answerIn(l.step))?.step;
  const taken = new Map<string, Set<string>>(), slots = new Map<string, number>();
  for (const [, ref, n] of last ? answerIn(last).matchAll(SLOT) : []) {
    const one = bare(slotValue(kept, ref!, n!));
    if (!one) continue;
    add(taken, one, ref!);
    slots.set(one, (slots.get(one) ?? 0) + 1);
  }
  const shown = figuresIn(answer);
  for (const [one, count] of slots) if (shown.filter((s) => s === one).length > count) taken.delete(one);
  return taken;
}

function figuresOf({ answer }: Kept): Set<string> {
  const found = new Set(figuresIn(answer.headline));
  const put = (v: Value | undefined, unit = "") => {
    if (v === null || v === undefined || typeof v === "boolean") return;
    const one = bare(figure(v, unit === "INR" || unit === "USD" || unit === "%" ? unit : ""));
    if (one) found.add(one);
  };
  for (const f of answer.facts) put(f.value, f.unit);
  for (const t of answer.tables) for (const row of t.rows) row.forEach((v, n) => put(v, t.units[n]));
  return found;
}

export type Piece = string | { figure: string; ref: string } | { mark: string } | { removed: true };

/** A piece of the answer, cut where something can be pressed. */
export function cut(text: string, proof: Proof): Piece[] {
  const found: { at: number; end: number; piece: Piece }[] = [];
  for (const m of text.matchAll(MARK)) {
    let at = m.index + 1;
    for (const ref of m[1]!.split(",")) {
      const name = ref.trim(), start = text.indexOf(name, at);
      at = start + name.length;
      if (proof.titles.has(name)) found.push({ at: start, end: at, piece: { mark: name } });
    }
  }
  for (let at = text.indexOf(REMOVED); at >= 0; at = text.indexOf(REMOVED, at + 1)) found.push({ at, end: at + REMOVED.length, piece: { removed: true } });
  for (const m of text.matchAll(FIGURE)) {
    const ref = stepOf(m[0], text.slice(m.index + m[0].length), proof);
    if (ref) found.push({ at: m.index, end: m.index + m[0].length, piece: { figure: m[0], ref } });
  }
  found.sort((a, b) => a.at - b.at);
  const pieces: Piece[] = [];
  let at = 0;
  for (const one of found) {
    if (one.at < at) continue;
    if (one.at > at) pieces.push(text.slice(at, one.at));
    pieces.push(one.piece);
    at = one.end;
  }
  if (at < text.length) pieces.push(text.slice(at));
  return pieces;
}

function stepOf(shown: string, after: string, proof: Proof): string {
  const one = bare(shown), from = proof.figures.get(one);
  if (!from || proof.own.has(one)) return "";
  // 2, 11 or 2026 stand in many places and prove nothing.
  if (/^\d{1,2}$|^(19|20)\d\d$/.test(shown)) return "";
  const only = (refs: Iterable<string>) => { const fit = [...refs].filter((r) => from.has(r)); return fit.length === 1 ? fit[0]! : ""; };
  return only(NEXT.exec(after)?.[1]!.split(",").map((r) => r.trim()) ?? []) || only(proof.taken.get(one) ?? []) || only(from);
}
