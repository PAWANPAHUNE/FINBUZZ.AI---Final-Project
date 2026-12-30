// The first visit: what this person was asked and how far they were shown round. Only this browser
// remembers it, for each account apart, and nothing in it says what somebody owns.
import { useQuery } from "@tanstack/react-query";
import { useSyncExternalStore } from "react";
import { api } from "../api/client";
import { nameOf } from "../workspaces/asked";

const KEPT = "finbuzz.first";

export interface Step {
  to: string;
  name: string;
  says: string;
  /** What it says before anything is saved as owned, where that is something else. */
  empty?: string;
}

/** Four steps, each on the real page and with something real to do there. */
export const STEPS: Step[] = [
  { to: "/app", name: "Read your day", says: "Each drop is one of your shares. Below the bar it lost, above it won.", empty: "Add what you own, and each share hangs here as a drop." },
  { to: "/app/portfolio", name: "Look at one risk", says: "Press “What if 2008 came back?” and see what would be left.", empty: "Add what you own, and see here what could hurt it." },
  { to: "/app/agents", name: "Hand over a job", says: "Pick a job and press Start, or just watch the example." },
  { to: "/app/harness", name: "See what agents may do", says: "They read freely. They change your records only after your yes." },
];

/** 0: nobody asked yet. 1 to 4: on that step. "over": shown, or left. */
export type At = number | "over";

const listening = new Set<() => void>();
const listen = (one: () => void) => {
  listening.add(one);
  addEventListener("storage", one);
  return () => { listening.delete(one); removeEventListener("storage", one); };
};

let own = "{}";
/** Without a memory in the browser it holds as long as the window does. */
const read = (): string => {
  try { return localStorage.getItem(KEPT) ?? "{}"; } catch { return own; }
};
function all(text: string): Record<string, At> {
  try { return JSON.parse(text) as Record<string, At>; } catch { return {}; }
}

export interface Visit {
  /** The account is known. Before that nothing is asked and nothing shown. */
  known: boolean;
  at: At;
  go: (at: At) => void;
}

export function useVisit(): Visit {
  const { data, isError } = useQuery({ queryKey: ["shell"], queryFn: api.shell }), email = data?.email ?? "";
  const text = useSyncExternalStore(listen, read), mine = nameOf([email]);
  const kept = all(text)[mine], at = kept === "over" || (typeof kept === "number" && kept >= 1 && kept <= STEPS.length) ? kept : isError ? "over" : 0;
  return {
    known: email !== "" || isError, at,
    go: (to) => {
      own = JSON.stringify({ ...all(read()), [mine]: to });
      try { localStorage.setItem(KEPT, own); } catch { /* it holds as long as the window */ }
      for (const one of listening) one();
    },
  };
}

/** Which step a page is, from 1. 0: none of them. */
export const stepAt = (path: string): number => STEPS.findIndex((s) => s.to === (path.replace(/\/+$/, "") || "/app")) + 1;

/** Holdings that nobody owns. The name says it wherever it stands, and so does the mark of the shell.
 *  Bought at the real closing prices of 1 June 2026, the same as in the demo (scripts/demo/seed.py). */
export const EXAMPLE = "Made-up example";
const HOLDINGS: [string, number, number][] = [
  ["INFY", 40, 1202.5], ["HDFCBANK", 60, 742.7], ["ICICIBANK", 35, 1239.7], ["RELIANCE", 30, 1320],
  ["ITC", 150, 279.65], ["SUNPHARMA", 20, 1796.5], ["LT", 10, 4010.8], ["BHARTIARTL", 18, 1810.6],
];
export const exampleHoldings = () => ({ name: EXAMPLE, holdings: HOLDINGS.map(([symbol, quantity, average_cost]) => ({ symbol, quantity, average_cost })) });
