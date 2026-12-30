import type { Answer } from "../../api/types";
import { NOT_KNOWN, day, figure, percent, rough } from "../../lib/figures";
import { fact, num, rows, text } from "../portfolio/answer";

/* What the checks against luck found, and every try there was. */

export interface Bead { at: number; text: string; says: string }
export interface Lane { name: string; beads: Bead[] }
export interface Luck { figure: string; verdict: string; lanes: Lane[]; own: { at: number; text: string } | null; passed: string }
export interface Tries { figure: string; verdict: string; tries: { height: number; says: string }[]; unseen: { from: string; to: string; looked: boolean; said: string } | null; strategy: string }

const MEANS: Record<string, string> = {
  holds: "This test found nothing that speaks against your rules.",
  weak: "Something speaks for your rules, but not every check was passed.",
  chance: "Luck explains this result as well as your rules do.",
  not_enough: "There are too few trades to say anything.",
};

const yearly = (label: string, value: unknown): Bead[] => {
  const at = num(value);
  return at === null ? [] : [{ at, text: percent(at), says: label }];
};

export function readLuck(a: Answer): Luck | null {
  const lanes: Lane[] = [
    { name: "With other numbers", beads: rows(a, "Other numbers, one at a time").filter((r) => r.Number !== "as tested").flatMap((r) => yearly(`${text(r.Number)} at ${figure(r["Moved to"] ?? null, "")}`, r["Change a year"])) },
    { name: "At twice the costs", beads: rows(a, "Twice the costs").slice(1).flatMap((r) => yearly("twice the costs", r["Change a year"])) },
    { name: "Begun on later days", beads: rows(a, "Begun on other days").flatMap((r) => yearly(`begun ${day(String(r["First day"]))}`, r["Change a year"])) },
  ].filter((l) => l.beads.length);
  if (!lanes.length) return null;
  const chance = fact(a, "Chance of luck"), own = num(fact(a, "Change a year")?.value), checks = rows(a, "What was checked");
  return {
    figure: chance ? rough(chance.value, chance.unit) : NOT_KNOWN,
    verdict: MEANS[text(a.data?.mark)] ?? a.headline,
    lanes, own: own === null ? null : { at: own, text: percent(own) },
    passed: checks.length ? `${checks.filter((r) => r.Result === "passed").length} of ${checks.length} checks passed` : "",
  };
}

export function readTries(a: Answer): Tries | null {
  const chart = a.charts?.find((c) => c.title.startsWith("Sharpe ratio of each try"));
  if (!chart) return null;
  const heights = chart.series["Sharpe ratio"] ?? [], told = rows(a, "Every try").reverse();
  const tries = heights.flatMap((v, i) => {
    const height = num(v), row = told.length === heights.length ? told[i] : undefined;
    return height === null ? [] : [{ height, says: row ? [text(row.What), text(row.Numbers).replaceAll("_", " "), figure(row.Change ?? null, "%")].filter(Boolean).join(", ") : `try ${i + 1}` }];
  });
  const chance = fact(a, "Chance of luck"), from = fact(a, "Held back from")?.value, to = fact(a, "Held back to")?.value, looked = a.data?.looked === true;
  return {
    figure: figure(fact(a, "Tries of this strategy")?.value, ""), tries, strategy: text(a.data?.name),
    verdict: num(chance?.value) === null ? "These rules were not yet tested against luck." : `Every try makes luck likelier. It stands at ${rough(chance!.value, chance!.unit)} now.`,
    unseen: from && to ? { from: day(String(from)), to: day(String(to)), looked, said: looked ? String(fact(a, "Unseen days")?.value ?? "") : "" } : null,
  };
}

/** The largest drops with which every lane keeps its own. */
export function beadFor(lanes: number[][], width: number, lane: number): number {
  for (let size = Math.round(Math.min(34, lane / 2.4)); size > 10; size -= 1)
    if (lanes.every((l) => swarm(l.map((x) => x * width), size + 2).every((p) => Math.abs(p.y) + size / 2 <= lane / 2 - 3))) return size;
  return 10;
}

/** Drops that would lie on each other step aside. `size`: the room of one. Gives a place for each, from the middle of its lane. */
export function swarm(xs: number[], size: number): { x: number; y: number }[] {
  const placed: { x: number; y: number }[] = [];
  return xs.map((x) => {
    let y = 0;
    for (let k = 0; k < 40; k++) {
      y = (k % 2 ? 1 : -1) * Math.ceil(k / 2) * size * 0.55;
      if (placed.every((p) => Math.hypot(p.x - x, p.y - y) >= size)) break;
    }
    const at = { x, y };
    placed.push(at);
    return at;
  });
}
