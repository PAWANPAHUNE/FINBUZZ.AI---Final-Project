import { grouped } from "../capability/typed";

/* A strategy as words that one can change. The box holds the whole text of a strategy file, or the name
   of a saved one; this reads the few words of it that a sentence says, and writes them back. The rest of
   the text stays as it is. What it does not know is "my own rules", and the box itself stands behind it. */

export type RuleName = "trend" | "breakout" | "pullback";

interface Rule { name: string; title: string; params: Record<string, number>; enter: string; exit: string }
const RULES: Record<RuleName, Rule> = {
  trend: { name: "above their average", title: "Above its average", params: { slow: 200 }, enter: "close > sma(close, slow)", exit: "close < sma(close, slow)" },
  breakout: { name: "at a new high", title: "New high", params: { up_days: 50, down_days: 20 }, enter: "close > highest(lag(close, 1), up_days)", exit: "close < lowest(lag(close, 1), down_days)" },
  pullback: { name: "in a dip of a rise", title: "Dip in a rise", params: { slow: 200, days: 14 }, enter: "close > sma(close, slow) and rsi(close, days) < 35", exit: "rsi(close, days) > 60" },
};
export const RULE_NAMES = Object.entries(RULES).map(([value, r]) => ({ value: value as RuleName, text: r.name }));

/** A name and not a text. */
export const isName = (strategy: string) => !!strategy.trim() && !/^\s*(id|enter|universe)\s*:/m.test(strategy);

const line = (text: string, key: string) => new RegExp(`^(\\s*${key}:\\s*)(.*)$`, "m").exec(text)?.[2]?.trim() ?? "";
const tight = (text: string) => text.replace(/\s+/g, "").replace(/^["']|["']$/g, "");

/** Which of the plain rules a text follows. null: something else. */
export function ruleOf(strategy: string): RuleName | null {
  const enter = tight(line(strategy, "enter")), exit = tight(line(strategy, "when"));
  return RULE_NAMES.find(({ value }) => tight(RULES[value].enter) === enter && tight(RULES[value].exit) === exit)?.value ?? null;
}

export const numberOf = (strategy: string, param: string): string => line(strategy, param);
export const withNumber = (strategy: string, param: string, to: string): string => put(strategy, param, to.replace(/[^\d.]/g, ""));

const put = (text: string, key: string, to: string) => text.replace(new RegExp(`^(\\s*${key}:[ \\t]*).*$`, "m"), (_, head: string) => head.trimEnd() + " " + to);

const INDEX: Record<string, string> = { NIFTY50: "Nifty 50", NIFTYNEXT50: "Nifty Next 50", NIFTY100: "Nifty 100", NIFTY200: "Nifty 200", NIFTY500: "Nifty 500", NIFTYBANK: "Nifty Bank", NIFTYIT: "Nifty IT", SP500: "S&P 500" };
const spaced = (index: string) => INDEX[index] ?? index.replace(/^NIFTY/, "Nifty ").replace(/(\D)(\d)/, "$1 $2").replace(/\s+/g, " ").trim();
const joined = (text: string) => Object.keys(INDEX).find((k) => INDEX[k]!.toLowerCase() === text.trim().toLowerCase()) ?? text.replace(/[\s&]+/g, "").toUpperCase();

/** The shares it may buy: the name of an index, or symbols with commas. */
export function sharesOf(strategy: string): string {
  const index = line(strategy, "index");
  if (index) return spaced(index);
  return line(strategy, "symbols").replace(/[[\]"']/g, "").split(",").map((s) => s.trim()).filter(Boolean).join(", ");
}

/** Few named shares cannot make ten places: each then takes its part of the money. */
export function withShares(strategy: string, shares: string): string {
  const names = shares.split(/[,;]/).map((s) => s.trim()).filter(Boolean);
  const isIndex = names.length === 1 && /^(nifty|s&p|sp ?500|sensex)/i.test(names[0]!);
  const universe = isIndex ? `index: ${joined(names[0]!)}` : `symbols: [${names.map((n) => JSON.stringify(n.toUpperCase())).join(", ")}]`;
  const places = isIndex ? 10 : Math.min(10, Math.max(1, names.length)), each = Math.floor((places === 1 ? 95 : 100) / places);
  let text = strategy.replace(/^(\s*)(index|symbols):.*$/m, (_, pad: string) => pad + universe);
  for (const [key, to] of [["weight_percent", each], ["positions", places], ["most_in_one_percent", places === 1 ? 100 : each]] as const) text = put(text, key, String(to));
  return text;
}

/** Another of the plain rules, for the same shares, with the same costs. */
export function withRule(strategy: string, rule: RuleName, usual: string): string {
  const from = isName(strategy) || !strategy.trim() ? usual : strategy, { title, params, enter, exit } = RULES[rule];
  let text = from.replace(/^params:\n(?:[ \t]+.*\n?)*/m, `params:\n${Object.entries(params).map(([k, v]) => `  ${k}: ${v}\n`).join("")}`);
  text = put(put(put(text, "enter", enter), "when", exit), "title", title);
  return put(text, "id", `${rule}-${sharesOf(from).toLowerCase().replace(/[^a-z0-9]+/g, "-")}`.slice(0, 40).replace(/-+$/, ""));
}

/** The rules as a person says them, for a job of an agent. */
export function saidOf(strategy: string): string {
  if (isName(strategy)) return `my saved strategy “${strategy.trim()}”`;
  const rule = ruleOf(strategy), of = (param: string) => grouped(numberOf(strategy, param));
  if (!rule) return "my own rules";
  const what = rule === "trend" ? `buy when the close is above its average of ${of("slow")} days, sell when it is below`
    : rule === "breakout" ? `buy at the highest close of ${of("up_days")} days, sell at the lowest of ${of("down_days")}`
    : `buy when a share is above its average of ${of("slow")} days and its RSI of ${of("days")} days is under 35, sell when the RSI goes over 60`;
  return `these rules for ${sharesOf(strategy)}: ${what}`;
}
