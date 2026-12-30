import type { Models } from "../api/types";
import { moment, number, percent } from "../lib/figures";

export { modelName } from "../lib/models";

const WORK: Record<string, string> = {
  sort_extract: "Sort and shorten texts", structured: "Choose tools and fill them in", explain: "Explain a result", check: "Check the work",
  research: "Plan and research", critical: "Judge an investment", improve: "Improve the agents",
};
/** A kind of work as a person says it; one that is new keeps the words of the server. */
export const workOf = (c: Models["classes"][number]): string => WORK[c.name] ?? c.means;

/** What is left of a model as a part of the whole, and the same in words. `null`: nobody knows it. */
export function leftOf(m: Models["limits"][number]): { part: number | null; says: string } {
  const used = m.plan_used as { five_hour?: number; seven_day?: number } | null;
  if (m.off) return { part: 0, says: m.off };
  if (m.stopped) return { part: 0, says: "stopped" };
  if (m.rests_until) return { part: 0, says: `rests until ${moment(m.rests_until)}` };
  if (used) {
    const week = 1 - (used.seven_day ?? 0), now = 1 - (used.five_hour ?? 0), part = Math.max(0, Math.min(1, week, now));
    return { part, says: `${percent(Math.round(part * 100))} left of your ${week <= now ? "Claude week" : "five Claude hours"}` };
  }
  if (m.requests_left !== null && m.requests_limit) return { part: Math.min(1, m.requests_left / m.requests_limit), says: `free, ${number(m.requests_left)} of ${number(m.requests_limit)} left today` };
  return { part: null, says: m.basis === "free" ? "free, not used yet" : "not used yet" };
}

/** No model can be asked at all: they are switched off here, or no key is saved. */
export const areOff = (limits: Pick<Models["limits"][number], "off">[]) => limits.length > 0 && limits.every((l) => l.off);
