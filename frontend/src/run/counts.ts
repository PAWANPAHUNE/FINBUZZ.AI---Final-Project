import type { Story } from "./harness";
import { many } from "./scene";
import { hasAnswer, placesOf, rootOf, sceneNow, type Place } from "./scene";

/* What the silver line says. True counts from the saved run and nothing else; at most eight words. */

const YOU = "You";

/** How much worked: services that ran, sources that were read, agents that were called. */
export function countsOf(s: Story): { services: number; sources: number; agents: number } {
  const ran = s.work.filter((t) => t.state === "done");
  return {
    services: new Set(ran.filter((t) => t.kind === "service").map((t) => t.uses ?? t.title)).size,
    sources: new Set([...(s.made_by?.sources ?? []), ...s.work.flatMap((t) => t.sources.map((x) => x.name))].filter((n) => n !== YOU)).size,
    agents: ran.filter((t) => t.kind === "helper").length,
  };
}

/** What became of the figures a model wrote. Nothing, when nothing was checked. */
function checkedOf({ checks: c }: Story): string {
  if (c.not_checked) return `${many(c.not_checked, "figure")} not checked`;
  if (c.removed) return `${many(c.removed, "figure")} taken out`;
  return c.proven ? "every figure checked" : "";
}

export function silverSays(s: Story): string {
  if (!s.run.over) {
    const now = sceneNow(s);
    if (now.asks) return "It waits for your yes";
    return bare(s.run.progress) || now.turn?.title || s.run.state;
  }
  if (!hasAnswer(s)) return s.run.status === "done" ? "It ended without an answer" : s.run.state;
  const { services, sources, agents } = countsOf(s), from = sources ? many(sources, "source") : "";
  if (s.made_by?.by === "code") {
    // An AI that was asked and stayed silent is told too: then the figures are still code's.
    if (s.work.some((t) => t.kind === "model" && t.state !== "done")) return "Worked out by code. No AI answered";
    return from ? `Worked out by code alone, from ${from}` : "Worked out by code alone";
  }
  const ran = services ? many(services, "service") : "";
  return [...(agents ? [many(agents, "agent"), ran] : [ran, from]), checkedOf(s)].filter(Boolean).join(", ") || (s.made_by?.says ?? s.run.state);
}
const bare = (text: string) => text.replace(/[\s.…]+$/, "");

/** Whose marks stand in the line: the services that ran, and for a single service what it read. */
export function silverMarks(s: Story, most = 6): Place[] {
  const all = placesOf(s), root = rootOf(s);
  const self: Place[] = root ? [{ id: `service:${root.uses ?? root.title}`, kind: "service", name: root.title }] : [];
  const worked = all.filter((p) => p.kind === "service" || p.kind === "agent" || p.kind === "program" || p.kind === "sum");
  const read = all.filter((p) => p.kind === "source");
  return [...self, ...worked, ...(root || worked.length < 3 ? read : [])].slice(0, most);
}
