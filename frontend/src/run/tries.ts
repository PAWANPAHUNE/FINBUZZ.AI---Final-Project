// The same job given again is one job with several tries, not several jobs.
import type { RunLine } from "../api/types";
import { isOpen } from "../lib/answer";
import { number } from "../lib/figures";
import { askedOf } from "../gym/missions";

export interface Tried {
  name: string;
  /** The one that says most: at work now, else the newest with an answer, else the newest. */
  run: RunLine;
  /** The others, the newest first. */
  others: RunLine[];
}

/** `names`: the ready jobs by their id. Their long texts would all begin alike. */
export function triedOf(runs: readonly RunLine[], names: ReadonlyMap<string, string> = new Map()): Tried[] {
  const by = new Map<string, RunLine[]>();
  for (const r of runs) { const name = names.get(r.mission ?? "") ?? askedOf(r.title); by.set(name, [...(by.get(name) ?? []), r]); }
  return [...by].map(([name, all]) => {
    const run = all.find(isOpen) ?? all.find((r) => r.has_answer) ?? all[0]!;
    return { run, others: all.filter((r) => r !== run), name };
  });
}

export function saysOf(jobs: readonly Tried[], waits: number): string {
  const works = jobs.filter((j) => isOpen(j.run)).length, tries = jobs.reduce((sum, j) => sum + 1 + j.others.length, 0), answered = jobs.filter((j) => j.run.has_answer).length;
  if (waits) return waits === 1 ? "One question of theirs waits for your yes." : `${waits} questions of theirs wait for your yes.`;
  if (works) return works === 1 ? "One job is at work now." : `${works} jobs are at work now.`;
  if (!jobs.length) return "Nothing yet. Give them a job, or watch how one goes.";
  const given = tries > jobs.length ? `${number(jobs.length, jobs.length === 1 ? "job" : "jobs")}, given ${tries} times` : number(jobs.length, jobs.length === 1 ? "job" : "jobs");
  return answered === jobs.length ? `${given}. ${jobs.length === 1 ? "It has" : "Each has"} an answer.` : `${given}. ${answered ? `${answered} of them ${answered === 1 ? "has" : "have"}` : "None has"} an answer.`;
}
