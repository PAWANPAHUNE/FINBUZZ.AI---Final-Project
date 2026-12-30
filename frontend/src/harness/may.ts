// What agents may do, read from the agents themselves (GET /api/gym/agents). `asks` holds the only
// services that change something and that an agent may start, each with a yes of the person.
import type { Agent } from "../api/types";
import type { IconName } from "../lib/Icon";

export interface Yours { key: string; name: string; icon: IconName; to: string }

/** What is the person's own, by the first word of the services that change it. */
const YOURS: Record<string, Yours> = {
  memory: { key: "memory", name: "Your notes", icon: "memory", to: "/app/harness/memory" },
  journal: { key: "journal", name: "Your journal", icon: "files", to: "/app/lab/journal" },
  portfolio: { key: "portfolio", name: "What you own", icon: "portfolio", to: "/app/portfolio" },
  risk: { key: "risk", name: "Your limits", icon: "yours", to: "/app/c/risk.set_limits" },
  practice: { key: "practice", name: "Orders", icon: "stop", to: "/app/settings/stop" },
};
const family = (service: string) => service.split(".")[0]!;

/** `asks`: an agent may change it after a yes. `never`: no agent can, only the person. */
export function mayOf(agents: Agent[]): { asks: Yours[]; never: Yours[] } {
  const asked = new Set(agents.flatMap((a) => a.asks.map(family)));
  const all = Object.values(YOURS);
  return { asks: all.filter((y) => asked.has(y.key)), never: all.filter((y) => !asked.has(y.key)) };
}
