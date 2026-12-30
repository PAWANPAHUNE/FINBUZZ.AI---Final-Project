import type { Answer, Value } from "../../api/types";
import { change, money, number, percent } from "../../lib/figures";
import { fact, num, rows } from "../portfolio/answer";

export interface Point { price: number; priceText: string; values: { value: number; text: string }[] }
/** One way, with the most that can be lost by it, always in sight. */
export interface Way { name: string; series: number; verdict: string; worstText: string; under: string }

export interface Curve {
  points: Point[];
  ways: Way[];
  /** The way shown first, and the point where the line stands first. */
  first: number;
  start: number;
  /** A second line, such as the worth today by a model. -1: none. */
  faint: number;
  breakEvens: { price: number; text: string }[];
  chanceText: string;
  warn: string;
  reacts: { label: string; text: string }[];
}

/** An amount, or the server's words when there is no limit. */
const isWords = (value: Value | undefined): value is string => typeof value === "string" && num(value) === null;
const capital = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const amount = (value: Value | undefined) => (isWords(value) ? capital(value) : money(value));
const unsigned = (value: Value | undefined) => (isWords(value) ? value : num(value) === null ? money(value) : money(Math.abs(num(value)!)));

export function readOptions(answer: Answer): Curve | null {
  const chart = answer.charts?.find((c) => c.kind === "line" && c.x.length > 1);
  if (!chart) return null;
  const names = Object.keys(chart.series);
  const all = chart.x.flatMap((x, i): Point[] => {
    const price = num(x), values = names.map((n) => num(chart.series[n]![i]));
    if (price === null || values.some((v) => v === null)) return [];
    return [{ price, priceText: number(x), values: values.map((v, at) => ({ value: v!, text: change(chart.series[names[at]!]![i], "INR") })) }];
  });
  if (all.length < 2) return null;

  const end = names.indexOf("At the first end");
  const faint = names.indexOf("Today");
  const breakEvens = ((answer.data?.break_evens ?? []) as number[]).map((price) => ({ price, text: number(price) }));
  const points = end >= 0 ? trim(all, end) : all;
  const ways = readWays(answer, names, end);
  const spot = num(fact(answer, "Price of the share or index")?.value);
  const stand = spot ?? breakEvens[0]?.price;
  const found = points.findIndex((p) => p.price === stand);
  const chance = fact(answer, "Chance of a gain")?.value;

  return {
    points, ways, faint, breakEvens,
    first: Math.max(0, ways.findIndex((w) => w.name === "Protective put")),
    start: found >= 0 ? found : Math.floor(points.length / 2),
    chanceText: num(chance) === null ? "" : percent(chance),
    warn: answer.notes?.some((n) => n.includes("leave margin")) ? "Selling options also needs margin with your broker, not counted here." : "",
    reacts: rows(answer, "How it reacts now").slice(0, 4).map((r) => ({ label: `If ${r.If}`, text: change(r["It changes by"], "INR") })),
  };
}

/** The long flat ends say nothing: three points of each are kept. All points shown are the answer's. */
function trim(points: Point[], series: number): Point[] {
  const at = (i: number) => points[i]!.values[series]!.value;
  let from = 0, to = points.length - 1;
  while (from < to && at(from + 1) === at(0)) from++;
  while (to > from && at(to - 1) === at(points.length - 1)) to--;
  return points.slice(Math.max(0, from - 2), Math.min(points.length, to + 3));
}

function readWays(a: Answer, names: string[], end: number): Way[] {
  const loss = fact(a, "Most loss")?.value;
  if (loss !== undefined) {
    const gain = fact(a, "Most gain")?.value;
    // The loss is the large figure under it, so the verdict does not say it again.
    const verdict = isWords(loss) ? "There is no limit to what you can lose."
      : isWords(gain) ? "Your loss is capped; the gain has no limit."
      : `Your loss is capped; the gain stops at ${unsigned(gain)}.`;
    return [{ name: "", series: Math.max(0, end), verdict, worstText: amount(loss), under: "the most you can lose" }];
  }
  const side = rows(a, "Side by side");
  if (side.length) {
    return side.flatMap((r): Way[] => {
      const name = String(r.Way), series = names.indexOf(name), worst = r["Worst case"];
      if (series < 0) return [];
      const lead = name === "Do nothing" ? "If you do nothing" : `With a ${name.toLowerCase()}`;
      const verdict = isWords(worst) ? `${lead}, there is no limit to the loss.` : `${lead}, this is the most you can lose.`;
      return [{ name, series, verdict, worstText: amount(worst), under: "the most you can lose" }];
    });
  }
  const worst = fact(a, "Worst within a move of 5%")?.value;
  return [{
    name: "", series: 0, worstText: amount(worst), under: "the most lost within a 5% move",
    verdict: worst === undefined ? a.headline : (num(worst) ?? 0) < 0 ? "A move of 5% can cost you this much." : "Within a 5% move you do not lose.",
  }];
}
