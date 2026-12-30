import type { Answer, Value } from "../../api/types";
import { day, figure, money, rough } from "../../lib/figures";

const factOf = (answer: Answer | undefined, label: string) => answer?.facts?.find((f) => f.label === label);

/** The server writes the index as NIFTY50. */
const plain = (text: string) => text.replace(/NIFTY(\d+)/g, "Nifty $1");

export function readTest(answer: Answer, more: Record<string, Answer> = {}) {
  const shown = (label: string) => {
    const found = factOf(answer, label);
    return figure(found?.value, found?.unit);
  };
  const chart = answer.charts?.[0];
  const mine = chart?.series["This strategy"];
  const names = Object.keys(chart?.series ?? {});
  const other = chart?.series[names.find((n) => n.startsWith("The same money")) ?? ""];
  const currency = answer.market === "US" ? "USD" : "INR";
  const dates = (chart?.x ?? []).map(String);
  const days = dates.map((x, i) => {
    const a = mine?.[i];
    const b = other?.[i];
    return {
      day: day(x),
      mine: typeof a === "number" ? a : null, mineShown: rough(a as Value, currency),
      index: typeof b === "number" ? b : null, indexShown: rough(b as Value, currency),
    };
  });

  const at = (label: string) => dates.indexOf(String(factOf(answer, label)?.value));
  const begin = at("Worst fall began on");
  const deep = at("Worst fall was deepest on");
  const over = at("Worst fall was over on");
  const summary = answer.data?.summary as { opening?: number; start?: string; end?: string } | undefined;
  const note = answer.notes?.find((n) => n.startsWith("Do not rely"));
  const yearly = factOf(answer, "Change a year")?.value;
  const beaten = factOf(answer, "Index, change a year")?.value;
  // Luck was tested for one saved version of the rules: another version's chance is not ours.
  const robust = more["backtest.robust"];
  const chance = robust?.data?.version_id === answer.data?.version_id ? factOf(robust, "Chance of luck") : undefined;
  return {
    mine: shown("Change a year"),
    /** 1: the rules did better than the index, -1: worse, 0: the same. */
    ahead: typeof yearly === "number" && typeof beaten === "number" ? Math.sign(yearly - beaten) : null,
    doubt: note ? `Do not rely on it yet: ${plain(note.replace(/^Do not rely on this result:\s*/, "")).split(". ")[0]!.replace(/\.$/, "")}.` : null,
    index: shown("Index, change a year"),
    opening: typeof summary?.opening === "number" ? { shown: money(summary.opening, currency), at: summary.opening } : null,
    end: shown("Account at the end"),
    change: shown("Change"),
    from: day(summary?.start ?? dates[0]),
    to: day(summary?.end ?? dates.at(-1)),
    days,
    fall: begin >= 0 && deep >= 0
      ? {
          begin, deep, over: over >= 0 ? over : days.length - 1, back: over >= 0,
          depth: shown("Worst fall"), indexDepth: shown("Index, worst fall"), length: shown("Length of the worst fall"),
        }
      : null,
    charges: shown("Charges paid"),
    trades: shown("Finished trades"),
    won: shown("Trades that won"),
    win: shown("Average win"),
    loss: shown("Average loss"),
    orders: shown("Orders"),
    tries: factOf(answer, "Tests of this strategy so far") ? shown("Tests of this strategy so far") : null,
    luck: chance ? figure(chance.value, chance.unit) : null,
    held: factOf(answer, "Held back from") ? { from: shown("Held back from"), to: shown("Held back to") } : null,
    warning: note ? plain(note.replace(/^Do not rely on this result:\s*/, "")) : null,
    rules: answer.tables?.find((t) => t.title === "The rules that were tested")?.rows
      .map((r) => plain(String(r[0])).replace(/\s*\[slow\]/g, "")) ?? [],
    name: typeof answer.data?.name === "string" ? answer.data.name : null,
  };
}

export type Tested = ReturnType<typeof readTest>;

export function verdict(view: Tested): string {
  if (!view.days.length) return "No test came back.";
  if (view.ahead === null) return "Your rules, tried on past days.";
  if (view.ahead === 0) return "Your rules did no better than simply holding the index.";
  return `Your rules did ${view.ahead > 0 ? "better" : "worse"} than simply holding the index.`;
}
