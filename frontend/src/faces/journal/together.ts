import type { Answer, Value } from "../../api/types";
import { change, rough } from "../../lib/figures";
import { fact, num, rows, text } from "../portfolio/answer";

/* All trades together, and the habits in them. The figures are the server's; a place is all that is worked out here. */

export interface Wire { name: string; won: number; lost: number; result: string; way: number }
export interface All { figure: string; way: number; verdict: string; wires: Wire[]; warning: string }

const money = (value: Value | undefined, unit: string) => rough(value, unit, change);

/** One wire of the abacus for each type of trade. */
export function readAll(a: Answer): All | null {
  const total = a.data?.total as { trades?: number; wins?: number; result?: number } | undefined;
  if (!total) return null;
  const unit = a.market === "US" ? "USD" : "INR", result = a.data?.result_of_all as Value;
  const wires = rows(a, "By type of trade").map((r) => {
    const trades = num(r.Trades) ?? 0, won = Math.round((trades * (num(r["Win rate"]) ?? 0)) / 100);
    return { name: text(r.Type) || "no type", won, lost: trades - won, result: money(r.Result, unit), way: Math.sign(num(r.Result) ?? 0) };
  });
  return {
    figure: money(result, unit), way: Math.sign(num(result) ?? 0), wires,
    verdict: total.trades ? `${total.wins} of ${total.trades} finished trades made money.` : "No trade is finished yet.",
    warning: [a.notes?.find((n) => n.startsWith("Only ")), apart(a, total.result ?? null, unit)].filter(Boolean).join(" "),
  };
}

/** Why the types do not add up to the result above them: a trade may be sold in two periods, and some are of no type here. */
function apart(a: Answer, whole: number | null, unit: string): string {
  const [earlier, wrong, parts] = ["result_of_earlier_sales", "result_proven_wrong", "result_of_part_sales"].map((n) => num(a.data?.[n] as Value) ?? 0) as [number, number, number];
  if (!earlier && !wrong && !parts) return "";
  const more = [wrong && `${money(wrong, unit)} of trades proven wrong`, parts && `${money(parts, unit)} of part sales`].filter(Boolean).join(" and ");
  return [
    `Each type counts its finished trades whole: ${money(whole, unit)} in all.`,
    earlier && `The result above has only the sales of this time, not the ${money(earlier, unit)} from before it.`,
    more && `The result above ${earlier ? "also " : ""}has ${more}.`,
  ].filter(Boolean).join(" ");
}

export interface Pan { name: string; at: number; average: string; trades: number }
export interface Saw { habit: string; pans: [Pan, Pan] }
export interface Habits { figure: string; under: string; verdict: string; saws: Saw[]; alone: string[]; broken: string; warning: string; trades: number }

const HABITS: Record<string, string> = {
  "Soon after a loss": "Soon after a loss", "Made larger while falling": "Buying more while it falls",
  "Time held": "How long you hold", "First trade of the day or later": "First trade of a day, or later", Direction: "Bought or sold first",
};

/** Each habit as two groups of the same trades: the one that did best, and the one that did worst. */
export function readHabits(a: Answer): Habits | null {
  if (!a.data?.groups) return null;
  const unit = a.market === "US" ? "USD" : "INR", saws: Saw[] = [], alone: string[] = [];
  for (const [title, habit] of Object.entries(HABITS)) {
    const pans = rows(a, title).flatMap((r): Pan[] => {
      const at = num(r.Average);
      return at === null ? [] : [{ name: text(r.Group), at, average: money(r.Average, unit), trades: num(r.Trades) ?? 0 }];
    }).sort((x, y) => x.at - y.at);
    if (pans.length > 1) saws.push({ habit, pans: [pans[0]!, pans.at(-1)!] });
    else if (pans.length) alone.push(habit);
  }
  saws.sort((x, y) => x.pans[0].at - y.pans[0].at);
  const worst = saws[0], costly = worst && worst.pans[0].at < 0, broken = num(fact(a, "Limits broken")?.value) ?? 0;
  return {
    saws, alone, trades: num(a.data.trades) ?? 0,
    figure: costly ? worst.pans[0].average : money(fact(a, "Result after charges")?.value ?? fact(a, "Result before charges")?.value, unit),
    under: costly ? `on average: ${worst.pans[0].name}` : "all trades together",
    verdict: costly ? `${worst.habit}: this habit costs you most.` : saws.length ? "No habit cost you money in these trades." : "These trades show no habit yet.",
    broken: broken ? `${broken === 1 ? "One limit" : `${broken} limits`} broken` : "",
    warning: a.notes?.find((n) => n.startsWith("Only ")) ?? "",
  };
}
