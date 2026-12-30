import type { Answer, Run } from "../api/types";
import { answerOf } from "../lib/answer";
import { factOf } from "../workspaces/cells";

/** One line of `practice.accounts`, as services/practice/look.py writes it. */
export interface Account {
  id: string;
  name: string;
  kind: "own" | "forward" | "contest" | "replay";
  market: string;
  /** The last evening that was worked. In a hidden replay it is a made-up date. */
  day: string | null;
  value: string;
  opening_cash: string;
  is_hidden: boolean;
  has_ended: boolean;
}

export const accountsOf = (run: Run | undefined): Account[] => ((run && answerOf(run))?.data.accounts as Account[] | undefined) ?? [];

/** Strategies and contests have pages of their own. */
export const yours = (all: Account[]) => all.filter((a) => a.kind === "own" || a.kind === "replay");

export const isReplay = (account: Account) => account.kind === "replay";

/** What a service calls the account: its name, which a person knows again in the list of runs. Two
 *  that ended may share one, and then only the number tells them apart. */
export const calledIn = (account: Account, all: Account[]) =>
  account.has_ended || all.some((a) => a.id !== account.id && a.name.toLowerCase() === account.name.toLowerCase()) ? account.id : account.name;

/** The page says above everything that it is a replay, and of which evening. */
export const bare = (headline: string) => headline.replace(/^(?:Hidden replay|Replay), evening of \d{1,2} \w{3} \d{4}: /, "");

/** Where an account stands after a run that worked its days. */
export function reached(answer: Answer | null): { day: string; value: string } | null {
  const day = factOf(answer, "Finished up to")?.value, value = factOf(answer, "Money and shares")?.value;
  return typeof day === "string" && value !== null && value !== undefined ? { day, value: String(value) } : null;
}

/** What `practice.look` says of the market as a whole. */
export const sharesOf = (answer: Answer | null | undefined): [symbol: string, name: string][] => (answer?.data.shares as [string, string][] | undefined) ?? [];
