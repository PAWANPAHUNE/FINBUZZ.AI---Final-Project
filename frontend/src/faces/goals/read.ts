import type { Answer } from "../../api/types";
import { NOT_KNOWN, figure, money, percent, rough } from "../../lib/figures";
import { fact, num, rows, table, text } from "../portfolio/answer";

export interface Chance { text: string; lit: number }
export interface Goal { name: string; years: number; cost: number; costText: string; neededText: string; reached: Chance | null }
export interface Ends { low: number; mid: number; high: number; lowText: string; midText: string; highText: string }
export interface Year { age: number; low: number; mid: number; high: number; lowText: string; midText: string; highText: string }
export interface Period { held: string; worst: number; middle: number; best: number; worstText: string; middleText: string; bestText: string }

export type View =
  /** `chance` and `ends` are with the sum the person pays (`canPay`). Without one there is no chance, and `ends` are with what the first goal needs (`endsPay`). */
  | { kind: "plan"; verdict: string; chance: Chance | null; needed: number; neededText: string; canPay: { value: number; text: string } | null; goals: (Goal & { reachedText: string })[]; ends: Ends | null; endsPay: string }
  | { kind: "retire"; verdict: string; chance: Chance | null; neededText: string; needed: number | null; points: Year[] }
  | { kind: "sum"; verdict: string; endText: string; inText: string; growthText: string; putIn: number; growth: number }
  | { kind: "record"; verdict: string; name: string; yearlyText: string; periods: Period[] }
  | { kind: "overlap"; verdict: string; overlapText: string; overlap: number; first: string; second: string; shares: { name: string; countsText: string }[] }
  | { kind: "none"; headline: string };

function chanceOf(value: unknown): Chance | null {
  const lit = num(value);
  return lit === null ? null : { text: `${figure(lit, "")} of 100`, lit };
}

export function readGoals(answer: Answer): View {
  return readPlan(answer) ?? readRetire(answer) ?? readSum(answer) ?? readRecord(answer) ?? readOverlap(answer) ?? { kind: "none", headline: answer.headline };
}

function readPlan(a: Answer): View | null {
  const needed = fact(a, "Needed each month for all goals")?.value;
  if (num(needed) === null || !table(a, "Your goals")) return null;
  // The large figure belongs to what the person entered. What would be needed stands beside it.
  const can = fact(a, "You can put in")?.value, pays = num(can) !== null;
  const chance = pays ? chanceOf(fact(a, "Reached with what you put in")?.value) : null;
  const shared = rows(a, "Your money, in the order of your goals");
  const reached = new Map(shared.map((r) => [r.Goal, num(r["Reached in"])]));
  const goals = rows(a, "Your goals").map((r) => {
    const lit = reached.get(r.Goal ?? "") ?? null;
    return {
      name: text(r.Goal), years: num(r.Years) ?? 0, cost: num(r["Cost then"]) ?? 0, costText: money(r["Cost then"]),
      neededText: money(r["Needed each month for it alone"]),
      reached: chanceOf(lit),
      reachedText: chanceOf(lit)?.text ?? NOT_KNOWN,
    };
  });
  const spread = new Map(rows(a, pays ? "The first goal, with what it gets of your money" : "The first goal, if you pay what it needs alone").map((r) => [r.Futures, r.Sum]));
  const [low, mid, high] = ["One of ten ended below", "Half ended below", "One of ten ended above"].map((k) => spread.get(k));
  const short = shared.filter((r) => r["Is that enough?"] !== "enough");
  return {
    kind: "plan", chance, goals,
    verdict: !pays ? `Pay this, and ${goals.length > 1 ? "each goal" : "your goal"} is likely to be met.`
      : short.length > 1 && short.length === goals.length ? `${money(can)} a month is not enough for any of these goals.`
      : short.length ? `${text(short[0]!.Goal)} needs more than ${money(can)} a month.`
      : goals.length === 1 ? "What you pay is enough for your goal."
      : chance && chance.lit < (num(a.data?.sure) ?? 80) ? "Each goal is covered; reaching all of them together is less sure."
      : "What you pay is enough for every goal.",
    needed: num(needed)!, neededText: money(needed),
    canPay: pays ? { value: num(can)!, text: money(can) } : null,
    ends: num(low) !== null && num(mid) !== null && num(high) !== null
      ? { low: num(low)!, mid: num(mid)!, high: num(high)!, lowText: money(low), midText: money(mid), highText: money(high) } : null,
    endsPay: pays ? money(can) : goals[0]?.neededText ?? NOT_KNOWN,
  };
}

function readRetire(a: Answer): View | null {
  const chance = chanceOf(fact(a, "Lasts in")?.value);
  const chart = a.charts?.find((c) => c.title.startsWith("Your money by age"));
  const needed = fact(a, "Needed each month until you stop")?.value;
  if (num(needed) === null && !chance) return null;
  const { "One of ten is below": low = [], "Half is below": mid = [], "One of ten is above": high = [] } = chart?.series ?? {};
  const points = (chart?.x ?? []).flatMap((age, i): Year[] => {
    const [l, m, h] = [num(low[i]), num(mid[i]), num(high[i])];
    return l === null || m === null || h === null ? []
      : [{ age: num(age) ?? 0, low: l, mid: m, high: h, lowText: money(low[i]), midText: money(mid[i]), highText: money(high[i]) }];
  });
  const verdict = !chance ? "Pay this until you stop, and your money is likely to last."
    : a.reason_code === "goal_not_reached"
    ? "Not enough yet to be sure your money lasts." : "Your money is likely to last as long as you asked.";
  return { kind: "retire", verdict, chance, points, neededText: money(needed), needed: num(needed) };
}

function readSum(a: Answer): View | null {
  const end = fact(a, "Value at the end"), put = fact(a, "Money put in"), grew = fact(a, "Growth");
  if (!end || !put || !grew) return null;
  return { kind: "sum", verdict: "This is what your saving becomes, if the return holds.", endText: rough(end.value, "INR"), inText: rough(put.value, "INR"), growthText: rough(grew.value, "INR"), putIn: num(put.value) ?? 0, growth: num(grew.value) ?? 0 };
}

function readRecord(a: Answer): View | null {
  const periods = rows(a, "Every holding period").flatMap((r): Period[] => {
    const [w, m, b] = [num(r.Worst), num(r.Middle), num(r.Best)];
    return w === null || m === null || b === null ? []
      : [{ held: text(r["Held for"]), worst: w, middle: m, best: b, worstText: percent(r.Worst), middleText: percent(r.Middle), bestText: percent(r.Best) }];
  });
  if (!periods.length) return null;
  const width = (p: Period) => p.best - p.worst;
  const steadier = width(periods.at(-1)!) < width(periods[0]!);
  const verdict = steadier ? "The longer people held this fund, the steadier it was." : "What this fund gave depends on how long it was held.";
  return { kind: "record", verdict, name: text(a.data?.name), yearlyText: percent(fact(a, "Return a year")?.value), periods };
}

function readOverlap(a: Answer): View | null {
  const largest = fact(a, "Largest overlap");
  const [pair] = rows(a, "Every pair");
  if (!largest || !pair) return null;
  return {
    kind: "overlap", verdict: (num(largest.value) ?? 0) > 0 ? "The two funds hold some of the same shares." : "No shares in common were found.",
    overlapText: figure(largest.value, largest.unit), overlap: num(largest.value) ?? 0,
    first: text(pair.Fund), second: text(pair["Fund "]),
    shares: rows(a, "Shares in both, the pair with most").map((r) => ({ name: text(r.Share), countsText: percent(r.Counts) })),
  };
}
