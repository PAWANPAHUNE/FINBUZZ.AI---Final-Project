// Which saved run a visitor sees first: the one that shows most of what the agents do.
import { useQueries } from "@tanstack/react-query";
import { api } from "../api/client";
import { hasAnswer, placesOf } from "../run/scene";
import type { Run } from "../api/types";
import type { Story } from "../run/harness";
import { saysOf } from "./Said";

/** Every service, helper and source counts, and so does what makes the work one's own: a yes, a
 *  check that sent something back, a plan. */
export function strengthOf(s: Story): number {
  if (!s.run.over || !hasAnswer(s)) return 0;
  const places = placesOf(s), of = (kind: string) => places.filter((p) => p.kind === kind).length;
  return 1 + 3 * of("service") + 4 * of("agent") + of("source") + of("yours") + of("sum") + of("program")
    + (s.yours.some((y) => y.state === "yes" || y.state === "no") ? 4 : 0) + (s.checks.rounds.length ? 2 : 0) + (s.plan.length ? 2 : 0);
}

/** A sentence that answers somebody. A line of a table, a heading, or "I could not" is none. */
export const speaks = (says: string): boolean =>
  /[.!?।]$/.test(says) && says.split(/\s+/).length >= 5 && !/^(?:I|It|This) (?:could|can|did)(?: ?not|n[’']t)\b/i.test(says) && !/^There is no\b/i.test(says);

export interface Seen { id: string; story: Story | undefined; run: Run | undefined }
/** The finished job that says most in words, and among those the one that shows most of the work. */
export function strongestOf(all: readonly Seen[]): string | null {
  const able = all.flatMap((a) => (a.story && a.run && strengthOf(a.story) && speaks(saysOf(a.story, a.run)) ? [{ id: a.id, is: strengthOf(a.story) }] : []));
  return able.sort((a, b) => b.is - a.is)[0]?.id ?? null;
}

/** Reads these runs. `undefined` until all are here, null when none of them speaks. */
export function useStrongest(ids: readonly string[]): string | null | undefined {
  return useQueries({
    queries: ids.flatMap((id) => [
      { queryKey: ["story", id], queryFn: (): Promise<Story | Run> => api.story(id), retry: false, refetchOnWindowFocus: false },
      { queryKey: ["run", id], queryFn: (): Promise<Story | Run> => api.run(id), retry: false, refetchOnWindowFocus: false },
    ]),
    combine: (all) => (all.some((q) => q.isPending) ? undefined : strongestOf(ids.map((id, n) => ({ id, story: all[2 * n]!.data as Story | undefined, run: all[2 * n + 1]!.data as Run | undefined })))),
  });
}
