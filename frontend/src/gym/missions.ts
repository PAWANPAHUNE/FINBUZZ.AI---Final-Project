// The ready jobs of the Gym, as GET /api/gym/missions gives them: docs/architecture/harness-view.md.
import { useQuery } from "@tanstack/react-query";
import { api, ApiError } from "../api/client";
import type { Effort } from "../api/types";
import type { Named } from "../run/harness";

export interface Box {
  name: string;
  label: string;
  value: string;
  help: string;
  kind?: "name" | "symbol" | "words" | "number" | "percent" | "day" | "days" | "months";
  /** What you saved under that name, when it is chosen from a list. */
  choices?: string[];
}

export interface Mission {
  id: string;
  title: string;
  you_get: string[];
  /** The words that are sent. `{name}` is the place of the box of that name. */
  task: string;
  role: Named;
  effort: Effort;
  limits: string[];
  reads: { what: string; why: string; private: boolean }[];
  services: { id: string; title: string; does: string; there: boolean }[];
  asks_for: Box[];
  needs: { what: string; there: boolean; open: string }[];
  /** Its newest finished run. */
  last: { run: string; at: string; seconds: number; state: string } | null;
}

/** None on a Finbuzz that has no ready jobs: then only your own words are left. */
export const useMissions = () => useQuery({
  queryKey: ["missions"], refetchOnWindowFocus: false,
  queryFn: () => api.missions().catch((error: unknown) => { if (error instanceof ApiError && [404, 405].includes(error.status)) return []; throw error; }),
});

/** Its name in a list: what comes before "and" or "with". The whole title stands over the run. */
export const shortOf = (title: string) => title.split(/, (?:and|with) /)[0]!;

const TELLS = 45;
/** What was asked in somebody's own words, in short: its first sentence, and the next one when the
 *  first only says where to look. */
export function askedOf(task: string): string {
  const all = task.trim().split(/(?<=[.?!।])\s+|\n+/);
  const says = all[0]!.length < TELLS && !/[?？]$/.test(all[0]!) && all[1] ? `${all[0]} ${all[1]}` : all[0]!;
  const ends = says.indexOf(":", TELLS);
  return ends < 0 ? says : says.slice(0, ends);
}

/** The words with the values in their places. */
export const filled = (text: string, values: Record<string, string>) => text.replace(/\{(\w+)\}/g, (all, name: string) => values[name] ?? all);
