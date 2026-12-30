import type { Answer } from "../../api/types";
import { figure, money, number, rough } from "../../lib/figures";
import { fact, noBrokerage, num, rows, table, text, type Row } from "../portfolio/answer";

const NAMES = ["Plan", "First alternative", "Second alternative"] as const;

export interface Slot {
  symbol: string;
  name: string;
  /** Percent of the money, for the size on screen. */
  now: number;
  after: number;
  nowText: string;
  afterText: string;
  afterMoneyText: string;
}

export interface Trade {
  symbol: string;
  name: string;
  side: "buy" | "sell";
  /** For the width of the stream. */
  value: number;
  sharesText: string;
  priceText: string;
  valueText: string;
  chargesText: string;
  from: string;
  to: string;
  why: string;
}

export interface Plan {
  id: string;
  aim: string;
  ordersText: string;
  movedText: string;
  chargesText: string;
  slots: Slot[];
  trades: Trade[];
  /** What it means, in one short sentence. */
  verdict: string;
  /** The person's limits and whether this plan keeps them. */
  limits: { text: string; kept: boolean; state: string }[];
}

export interface Plans {
  plans: Plan[];
  /** Value of everything today, for the scale of the streams. */
  total: number | null;
  why: string;
  /** The charges shown leave out the broker's own fee. */
  noBrokerage: boolean;
}

const WHY_NONE: Record<string, string> = {
  no_targets: "No wished shares are saved or entered, so there is nothing to move towards.",
};

const sentence = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

export function readPlans(answer: Answer, more: Record<string, Answer> = {}, called: Record<string, string> = {}): Plans {
  const names = namesIn([answer, ...Object.values(more)]);
  const nameOf = (s: string) => (s === "cash" ? "Cash" : called[s] ?? names.get(s) ?? s);
  const shares = rows(answer, "Shares of the money");
  const side = rows(answer, "Side by side");
  const counted = countedGroups(answer);
  const cashAfter = fact(answer, "Cash after it")?.value;

  const plans = NAMES.flatMap((id): Plan[] => {
    const own = side.find((r) => r.Plan === id);
    const title = `${id}: what it would buy and sell`;
    if (!own || !table(answer, title)) return [];
    const aim = sentence(text(own.Goal));
    const limits = rows(answer, "Limits after rounding and charges")
      .filter((r) => r.Plan === id)
      .map((r) => ({ text: text(r.Limit), kept: r.State === "ok", state: text(r.State) }));
    const slots = shares.map((r): Slot => {
      const symbol = text(r.Holding);
      return {
        symbol,
        name: nameOf(symbol),
        now: num(r.Now) ?? 0,
        after: num(r[id]) ?? 0,
        nowText: rough(r.Now, "%"),
        afterText: rough(r[id], "%"),
        afterMoneyText: symbol === "cash" && id === "Plan" && cashAfter !== undefined ? money(cashAfter) : "",
      };
    });
    const trades = rows(answer, title).map((r): Trade => {
      const symbol = text(r.Symbol);
      const slot = slots.find((s) => s.symbol === symbol);
      const sell = r.Side === "sell";
      return {
        symbol,
        name: nameOf(symbol),
        side: sell ? "sell" : "buy",
        value: num(r.Value) ?? 0,
        sharesText: figure(r.Shares, "shares").replace(/^1 shares$/, "1 share"),
        priceText: money(r.Price),
        valueText: money(r.Value),
        chargesText: money(r.Charges),
        from: slot?.nowText ?? "",
        to: slot?.afterText ?? "",
        why: whyOf(symbol, sell, aim, counted, limits),
      };
    });
    return [{ id, aim, ordersText: number(own.Orders), movedText: money(own["Bought and sold"]), chargesText: rough(own.Charges, "INR"), slots, trades, limits, verdict: verdictOf(number(own.Orders), limits, trades, answer.data?.inside_now === true) }];
  });

  return {
    plans,
    total: num(fact(answer, "Value today")?.value),
    noBrokerage: noBrokerage(answer),
    why: plans.length ? "" : WHY_NONE[answer.reason_code] ?? "This answer has no plan, so there is nothing to move.",
  };
}

function verdictOf(orders: string, limits: Plan["limits"], trades: Trade[], inside: boolean): string {
  const these = `${orders} ${orders === "1" ? "order" : "orders"}`, buys = trades.every((t) => t.side === "buy");
  const group = (text: string) => text.split(":")[0];
  const broken = limits.find((l) => !l.kept);
  if (broken) return `Even after ${these}, your limit on ${group(broken.text)} is not kept.`;
  // Nothing was broken before the plan: no order "brings" anybody within anything.
  if (inside && !trades.length) return "You are inside your limits. Nothing needs to change.";
  if (inside) return `You are inside your limits. ${these} ${buys ? "put new money to work" : "would only change the mix"}.`;
  if (limits.length === 1) return `${these} bring you within your limit on ${group(limits[0]!.text)}.`;
  if (limits.length) return `${these} bring you within your limits.`;
  return buys ? `${these} put your new money to work.` : `${these} move you to this plan.`;
}

/** Which holdings belong to a group that a limit names, such as banks. */
function countedGroups(answer: Answer): Map<string, string[]> {
  const found = new Map<string, string[]>();
  for (const t of answer.tables ?? []) {
    const group = /^What counts as (.+)$/.exec(t.title)?.[1];
    if (group) found.set(group, rows(answer, t.title).filter((r: Row) => r.Counts === "yes").map((r) => text(r.Holding)));
  }
  return found;
}

function whyOf(symbol: string, sell: boolean, aim: string, counted: Map<string, string[]>, limits: Plan["limits"]) {
  const aimed = `Aim: ${aim.toLowerCase()}.`;
  for (const [group, members] of counted) {
    const limit = limits.find((l) => l.text.startsWith(`${group}:`));
    if (sell && limit && members.includes(symbol)) return `Counts under your limit on ${limit.text}.`;
  }
  return aimed;
}

function namesIn(answers: Answer[]): Map<string, string> {
  const names = new Map<string, string>();
  for (const a of answers) {
    const draft = (a.data?.draft as { rows?: Row[] } | undefined)?.rows ?? [];
    for (const r of [...draft, ...rows(a, "Holdings")]) {
      const symbol = text(r.symbol ?? r.Symbol), name = text(r.name ?? r.Name);
      if (name && name !== symbol) names.set(symbol, name.replace(/( Industries)? Limited$/, ""));
    }
  }
  return names;
}
