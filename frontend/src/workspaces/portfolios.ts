import { useEffect, useSyncExternalStore } from "react";
import type { Run } from "../api/types";
import { answerOf, isOpen } from "../lib/answer";
import { nameOf, useAsked, type Asked } from "./asked";
import { rowsOf, tablesOf, words } from "./cells";

const CHOSEN = "finbuzz.portfolio";
export const ALL = "*";
const listening = new Set<() => void>();

/** Not the name but its mark stays in this tab: the name is the person's own, and somebody else may
 *  sign in here after them. It never stands in the address. */
export function choose(name: string): void {
  sessionStorage.setItem(CHOSEN, nameOf([name]));
  for (const one of listening) one();
}

const listen = (one: () => void) => {
  listening.add(one);
  return () => void listening.delete(one);
};
const chosen = () => sessionStorage.getItem(CHOSEN) ?? "";

export interface Portfolios {
  /** What the person owns, and where plans may stand also these, after them. */
  names: string[];
  plans: string[];
  name: string;
  held: string[];
  market: string;
  reading: boolean;
  /** Why the saved portfolios could not be read. "" when they were, also when there is none. */
  lost: string;
}

let looksAt = "";
/** The portfolio that the last page looked at, for the mark around every page. */
export const useLookedAt = () => useSyncExternalStore(listen, () => looksAt);

const NONE = "no_portfolio";
/** A service that refuses gives its reason with the result. A run that broke has its own. */
const codeOf = (run: Run | undefined) => run?.reason_code || run?.result?.reason_code;
const works = ({ state, run }: Asked) => state === "reading" || state === "working" || (!!run && isOpen(run));
const lostIn = ({ state, run, error }: Asked) =>
  state === "failed" ? error?.message || "the server does not answer" : run && !answerOf(run) && codeOf(run) !== NONE ? run.reason || run.state : "";

/** The saved portfolios, the one that is looked at, and the shares in it. A plan is not something
 *  that a person owns, so it stands only where `plans` lets it. */
export function usePortfolios(on: boolean, plans = false): Portfolios {
  const wanted = useSyncExternalStore(listen, chosen);
  const list = useAsked(on ? { capability: "portfolio.list", given: {} } : null);
  const all = rowsOf(list.run && answerOf(list.run), "Saved portfolios").map((r) => words(r.Name)).filter(Boolean);
  // The list does not say which are plans. The daily report holds only what is owned.
  const report = useAsked(on && all.length ? { capability: "report.daily", given: {} } : null);
  const daily = report.run && answerOf(report.run);
  const reported = daily ? tablesOf(daily, "Your portfolios today").flat().map((r) => words(r.Portfolio)) : codeOf(report.run) === NONE ? [] : null;
  const owned = reported ? all.filter((n) => reported.includes(n)) : all;
  const planned = all.filter((n) => !owned.includes(n));
  const names = plans ? [...owned, ...planned] : owned;
  const unsure = all.length > 0 && !reported && works(report);
  const name = unsure ? "" : wanted === nameOf([ALL]) && owned.length > 1 ? ALL : names.find((n) => nameOf([n]) === wanted) ?? names[0] ?? "";
  useEffect(() => {
    if (!name || name === looksAt) return;
    looksAt = name;
    for (const one of listening) one();
  }, [name]);
  const health = useAsked(name ? { capability: "portfolio.health", given: { portfolio: name } } : null);
  const answer = health.run && answerOf(health.run);
  const held = rowsOf(answer, "Holdings").filter((r) => r.Kind === "share").map((r) => words(r.Symbol)).filter(Boolean);
  return {
    names, plans: planned, name, held: [...new Set(held)], market: answer?.market ?? "IN",
    reading: on && (works(list) || unsure || (!!name && works(health))), lost: on ? lostIn(list) : "",
  };
}
