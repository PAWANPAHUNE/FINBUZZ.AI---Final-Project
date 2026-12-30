import type { Run } from "../api/types";
import { KEYS, type FeatureKey } from "../guide/features";
import { answerOf, isOpen } from "../lib/answer";
import type { Job } from "../page/Feature";

/** The job of a feature for an agent, in the words of the guide, with this page's own share or index
 *  in place of the example. `changes` go in the order of `agent.change`. */
export function jobOf(feature: FeatureKey, ...changes: (string | undefined)[]): Job {
  const { agent } = KEYS[feature];
  const task = agent.change.reduce((text, { word }, n) => (changes[n] ? text.replaceAll(word, changes[n]) : text), agent.task);
  return { agent: agent.role.id, effort: agent.effort, task, ...(!changes.some(Boolean) && { of: feature }) };
}

/** Titan (TITAN), or only the symbol when no list knows the name. */
export const called = (symbol: string, name?: string) => (name && name !== symbol ? `${name} (${symbol})` : symbol);

/** The run the silver line speaks of: the one still at work, else one that answered, else any. */
export const telling = (runs: (Run | undefined)[]) => runs.find((r) => r && isOpen(r)) ?? runs.find((r) => r && answerOf(r)) ?? runs.find((r) => r);
