import type { Answer, Table } from "../../api/types";
import { day, figure, money, NOT_KNOWN } from "../../lib/figures";
import { says } from "./measures";

const factOf = (answer: Answer, label: string) => answer.facts?.find((f) => f.label === label)?.value;
const tableOf = (answer: Answer, title: string): Table | undefined => answer.tables?.find((t) => t.title === title);
const count = (value: unknown): number | null => (typeof value === "number" ? value : null);

export interface Layer { rule: string; n: number; shown: string }

/** "Price on profit x" is a figure in times, "Return on equity %" one in percent. */
function measured(column: string, value: unknown) {
  const found = /^(.*?)\s+(x|%)$/.exec(column);
  const unit = found?.[2] ?? "";
  return { label: found?.[1] ?? column, shown: figure(value as number | null, unit) };
}

export function readSieve(answer: Answer) {
  // A filter says what each rule of the person removed. A pattern screen says what was left.
  const removed = tableOf(answer, "First rule that each other share broke");
  const left = tableOf(answer, "How the list got smaller");
  const layers: Layer[] = (removed ?? left)?.rows.map((r) => ({
    rule: String(r[0]), n: Number(r[1]), shown: figure(r[1]),
  })) ?? [];
  const fitting = tableOf(answer, "Shares that fit");
  const currency = answer.market === "US" ? "USD" : "INR";
  const stay = fitting?.rows.map((row) => ({
    symbol: String(row[0]),
    close: money(row[1], currency),
    figures: fitting.columns.slice(2).map((c, i) => measured(c, row[i + 2])),
  })) ?? [];
  const graded = tableOf(answer, "Graded shares, best first")?.rows.map((row) => ({
    symbol: String(row[0]),
    close: money(row[8], currency),
    figures: [{ label: "Score", shown: figure(row[1]) }, { label: "Grade", shown: figure(row[2]) }],
  })) ?? [];
  const when = answer.data?.day;
  const said = answer.data?.rules;
  // The rules as the server read them, in the order in which it asked them.
  const rules = Array.isArray(said) ? said.map(String) : layers.map((l) => l.rule);
  const by = [...layers].sort((a, b) => b.n - a.n), most = by[0] && by[0].n > (by[1]?.n ?? 0) ? by[0] : null;
  return {
    yours: !left,
    rules,
    /** More than half of those that fell, fell at that one rule. */
    mostly: !!most && most.n * 2 > layers.reduce((sum, l) => sum + l.n, 0),
    /** The rule at which most shares fell, without its figure. Two that stopped as many: none. */
    hardest: left || layers.length < 2 || !most ? null : /^(.+?) (?:below|at most|above|at least|from|is) /.exec(most.rule)?.[1] ?? null,
    day: day(typeof when === "string" ? when : undefined),
    looked: figure(factOf(answer, "Shares looked at")),
    lookedN: count(factOf(answer, "Shares looked at")),
    fit: factOf(answer, "Shares that fit") === undefined ? NOT_KNOWN : figure(factOf(answer, "Shares that fit")),
    fitN: count(factOf(answer, "Shares that fit")),
    leftOut: count(factOf(answer, "Left out")) ? figure(factOf(answer, "Left out")) : null,
    layers,
    /** How many could be judged: those set aside never fall through a rule. A position only. */
    judgedN: (count(factOf(answer, "With enough data")) ?? count(factOf(answer, "Shares looked at")) ?? 0)
      - (tableOf(answer, "Could not be judged")?.rows.length ?? 0),
    stay: stay.length ? stay : graded,
    aside: tableOf(answer, "Could not be judged")?.rows.map((r) => ({ symbol: String(r[0]), why: String(r[1]) })) ?? [],
  };
}

export type Sieve = ReturnType<typeof readSieve>;

/** The words after the large count: what it means, not the count again. */
export function verdict(view: Sieve): string {
  const one = view.fitN === 1;
  if (!view.yours) return one ? "share shows the pattern." : "shares show the pattern.";
  const passes = one ? "share passes." : "shares pass.";
  // Nobody failed: there was nothing to judge them by, and no other rule would help.
  if (view.fitN === 0 && view.judgedN <= 0) return "shares pass. The accounts to judge them by are missing.";
  // Who could not be judged neither passed nor failed, so nothing is said of "the others".
  const left = unjudged(view);
  if (left) return `${passes} ${left}.`;
  if (view.fitN === 0) return "shares pass. Loosen a rule and sift again.";
  if (!view.hardest) return passes;
  const rule = says(view.hardest);
  return view.mostly ? `${passes} Most others fail on their ${rule.charAt(0).toLowerCase()}${rule.slice(1)}.` : `${passes} ${rule} stops the most.`;
}

/** Those without a price or a figure. Without them the counts on the page do not add up. */
export function unjudged(view: Sieve): string {
  const many = (view.lookedN ?? 0) - view.judgedN;
  return many > 0 && view.judgedN > 0 ? `${figure(many)} of ${view.looked} could not be judged` : "";
}

/** Where each drop comes to rest: the number of its mesh, or -1 for the tray at the bottom. `per`
 *  shares are one drop, so that a list of 500 stays a picture. */
export function fatesOf(view: Sieve): { fates: number[]; per: number } {
  const stopped = view.layers.map((l, k) => (view.yours ? l.n : Math.max(0, (view.layers[k - 1]?.n ?? view.lookedN ?? l.n) - l.n)));
  const all = stopped.reduce((a, b) => a + b, 0) + (view.fitN ?? 0), per = Math.max(1, Math.ceil(all / 140));
  const drops = (n: number, of: number) => Array.from({ length: Math.ceil(n / per) }, () => of);
  return { fates: [...stopped.flatMap(drops), ...drops(view.fitN ?? 0, -1)], per };
}
