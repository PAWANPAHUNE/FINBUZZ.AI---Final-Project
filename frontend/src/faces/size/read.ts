import type { Answer } from "../../api/types";
import { figure, money, number, percent, rough } from "../../lib/figures";
import { fact, noBrokerage, num, rows, text } from "../portfolio/answer";

export interface Rule { name: string; shares: number; sharesText: string; sets: boolean }
export interface Line { name: string; value: number; text: string }

export type View =
  | {
      kind: "size"; verdict: string; shares: number; lossText: string; chargesText: string; chargesPart: number;
      entry: number | null; entryText: string; stop: number | null; stopText: string; percent: number | null; percentText: string;
      neededText: string; rules: Rule[]; symbol: string; without: string;
    }
  | { kind: "cost"; verdict: string; without: string; totalText: string; moveText: string; afterText: string; lines: Line[] }
  | {
      kind: "check"; verdict: string; reasons: { about: string; why: string[] }[];
      planned: number | null; plannedText: string; with: number | null; withText: string;
    }
  | { kind: "none"; verdict: string };

const WITHOUT = ", without brokerage";

const RULES: Record<string, string> = {
  risk: "your accepted risk", cash: "your cash", "position limit": "your limit on one share",
  "saved position limit": "your saved limit on one share", "sector limit": "your limit on one sector",
  "saved limit for one trade": "your saved limit for one trade",
};

/** Only the answer itself: another answer here is of another trade and is never mixed in. */
export function readSize(answer: Answer, _more: Record<string, Answer> = {}): View {
  return readShares(answer) ?? readCost(answer) ?? readCheck(answer) ?? { kind: "none", verdict: "No size came back." };
}

function readShares(a: Answer): View | null {
  const shares = num(fact(a, "Shares")?.value);
  if (shares === null) return null;
  const loss = fact(a, "Loss at the stop")?.value, charges = fact(a, "Charges if stopped out")?.value;
  const stop = fact(a, "Stop")?.value, entry = a.data?.entry as string | undefined;
  const share = fact(a, "Loss in percent of the account")?.value;
  const sets = text(fact(a, "Set by")?.value);
  const rules = rows(a, "What each rule allows").map((r): Rule => ({
    name: RULES[text(r.Rule)] ?? text(r.Rule), shares: num(r.Shares) ?? 0, sharesText: figure(r.Shares, ""), sets: r.Rule === sets,
  }));
  const short = num(entry) !== null && num(stop) !== null && num(entry)! < num(stop)!;
  return {
    kind: "size", shares, rules, without: noBrokerage(a) ? WITHOUT : "",
    verdict: `${short ? "Sell" : "Buy"} at most ${number(shares, "shares")}; ${RULES[sets] ?? "your limits"} sets that.`,
    lossText: rough(loss, "INR"), chargesText: rough(charges, "INR"),
    chargesPart: num(loss) ? Math.min(1, (num(charges) ?? 0) / num(loss)!) : 0,
    entry: num(entry), entryText: money(entry), stop: num(stop), stopText: money(stop),
    percent: num(share), percentText: percent(share),
    neededText: money(fact(a, "Money needed")?.value), symbol: text(a.data?.symbol),
  };
}

function readCost(a: Answer): View | null {
  const even = fact(a, "Break-even price"), total = fact(a, "All charges");
  if (!even || !total) return null;
  return {
    kind: "cost", without: noBrokerage(a) ? WITHOUT : "", verdict: `The price must reach ${money(even.value)} before you gain anything.`,
    totalText: rough(total.value, "INR"), moveText: percent(fact(a, "Move needed")?.value),
    afterText: money(fact(a, "Result after charges")?.value),
    lines: rows(a, "Charges").map((r) => ({ name: text(r.Charge), value: num(r.Together) ?? 0, text: money(r.Together) }))
      .filter((l) => l.value > 0).sort((x, y) => y.value - x.value),
  };
}

function readCheck(a: Answer): View | null {
  if (!fact(a, "Decision")) return null;
  const why = new Map<string, string[]>();
  for (const r of rows(a, "Why")) why.set(text(r.Check), [...(why.get(text(r.Check)) ?? []), text(r.Reason)]);
  const [loss] = rows(a, "Loss at the stop");
  return {
    kind: "check", verdict: a.headline, reasons: [...why].map(([about, list]) => ({ about, why: list })),
    planned: num(loss?.["You planned"]), plannedText: money(loss?.["You planned"]),
    with: num(loss?.["With charges"]), withText: money(loss?.["With charges"]),
  };
}
