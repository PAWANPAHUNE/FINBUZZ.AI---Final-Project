// What a person wants to do, in their own words, and the services that do it. The sentences are
// data (wants.json). A service that nobody wrote a sentence for still stands in the last group.
import type { Capability, Service } from "../api/types";
import held from "./wants.json";

export interface Want {
  want: string;
  services: string[];
  /** Other words somebody may type for it. */
  also?: string;
}
export interface Moment { moment: string; wants: Want[] }

/** A want whose services are in this build. */
export interface Way { want: string; also: string; does: Capability[] }
export interface Ways { moment: string; ways: Way[] }

export const MOMENTS: Moment[] = held;
export const REST = "More that Finbuzz can do";

/** Only what this build has. A service that joins later appears here by itself. */
export function waysOf(moments: Moment[], services: Service[]): Ways[] {
  const known = new Map(services.flatMap((s) => s.capabilities.map((c) => [c.id, c] as const)));
  const named = new Set(moments.flatMap((m) => m.wants.flatMap((w) => w.services)));
  const found = moments.map((m) => ({
    moment: m.moment,
    ways: m.wants.map((w) => ({ want: w.want, also: w.also ?? "", does: w.services.flatMap((id) => known.get(id) ?? []) })).filter((w) => w.does.length > 0),
  }));
  const rest = [...known.values()].filter((c) => !named.has(c.id)).map((c) => ({ want: c.title, also: c.does, does: [c] }));
  return [...found, { moment: REST, ways: rest }].filter((m) => m.ways.length > 0);
}

const SAID_BY_ALL = new Set("a an and am are as at be can could do does for from have how i if in into is it know me much my not of on or see show so tell that the there these this to want was what when where which who why will with would you".split(" "));
const words = (text: string) => text.toLowerCase().split(/[^\p{L}\p{N}]+/u).filter(Boolean);
const MOST = 12;

/** The wants that fit what was typed, the best first. A word that fits few wants says more than one
 *  that fits many, and the sentence itself says more than the description of its service. */
export function fitting(typed: string, held: Ways[]): Way[] {
  const all = words(typed), asked = all.filter((w) => !SAID_BY_ALL.has(w));
  const looked = held.flatMap((m) => m.ways).map((way) => ({
    way, near: words(`${way.want} ${way.also}`), far: words(way.does.map((c) => `${c.title} ${c.does}`).join(" ")), score: 0,
  }));
  for (const word of asked.length ? asked : all) {
    const starts = (list: string[]) => list.some((w) => w.startsWith(word) || (w.length > 3 && word.startsWith(w)));
    const hits = looked.map((l) => (starts(l.near) ? 3 : starts(l.far) ? 1 : 0));
    const count = hits.filter(Boolean).length;
    looked.forEach((l, n) => { l.score += hits[n]! / (count || 1) ** 0.5; });
  }
  return looked.filter((l) => l.score > 0).sort((a, b) => b.score - a.score).slice(0, MOST).map((l) => l.way);
}
