// Who stands on the stage, and where. Whoever may work stands there from the start, asleep, and
// wakes up when it is used. Nobody moves when another one comes.
import { agentOf, FINDER, isBehind, placesOf, type Place } from "./scene";
import type { Story } from "./harness";

/** The rows of the tools, and how many of them may sleep. */
const ROOMS = 6, SLEEPERS = 5;

export interface May { id: string; title: string }

/** Who may work in a run that goes on and has not yet: the parts of the plan, then the services that
 *  were laid before the model; before that is known, those that its ready job names (`may`). An agent
 *  always looks through all services first. A run that is over shows only who worked. */
export function asleepOf(s: Story, may: readonly May[] = []): Place[] {
  if (s.run.over) return [];
  const used = new Set(placesOf(s).map((p) => p.id));
  const planned = s.plan.filter((p) => p.who && p.state === "next").map((p) => agentOf(s, null, p));
  const offered = [...may, ...(s.context.offered ?? []).filter((o) => o.kind === "service")].map((o): Place => ({ id: `service:${o.id}`, kind: "service", name: o.title }));
  const all = [...(s.run.role ? [FINDER] : []), ...planned, ...offered];
  return all.filter((p, n) => !used.has(p.id) && all.findIndex((x) => x.id === p.id) === n).slice(0, SLEEPERS);
}

/** The seats of a run at this moment. At its end the seats of those who were never called close up. */
export function seated(before: readonly Place[], s: Story, may?: readonly May[]): Place[] {
  const used = placesOf(s), worked = new Set(used.map((p) => p.id));
  return seatsOf(s.run.over ? before.filter((p) => worked.has(p.id)) : before, used, asleepOf(s, may));
}

/** The places in the order of their seats. A newcomer takes the next free seat; when the rows are
 *  full, the seat of one that still sleeps. */
export function seatsOf(before: readonly Place[], used: readonly Place[], asleep: readonly Place[]): Place[] {
  const woke = new Set(used.map((p) => p.id)), out = before.map((p) => used.find((u) => u.id === p.id) ?? p);
  const has = (p: Place) => out.some((o) => o.id === p.id), tools = () => out.filter((o) => !isBehind(o)).length;
  for (const p of used) {
    if (has(p)) continue;
    const free = !isBehind(p) && tools() >= ROOMS ? out.findLastIndex((o) => !isBehind(o) && !woke.has(o.id)) : -1;
    if (free < 0) out.push(p); else out[free] = p;
  }
  for (const p of asleep) if (!has(p) && tools() < ROOMS) out.push(p);
  return out;
}
