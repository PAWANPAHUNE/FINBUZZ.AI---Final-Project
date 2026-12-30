import { api } from "../api/client";
import type { RunLine } from "../api/types";

const GYM = "gym.task";
/** A whole job for an agent, also when it was given from the page of the service. */
export const isJob = (run: Pick<RunLine, "kind" | "ref">) => run.kind === "gym" || run.ref === GYM;
/** The newest of them, however many services ran since. */
export const ownJobs = async (): Promise<RunLine[]> => {
  const all = new Map((await Promise.all([api.runsOf("gym"), api.runsFor(GYM)])).flat().map((r) => [r.id, r]));
  return [...all.values()].sort((a, b) => b.created_at.localeCompare(a.created_at));
};
