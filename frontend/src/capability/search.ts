import type { Capability, Service } from "../api/types";

const words = (text: string) => text.toLowerCase().split(/[^\p{L}\p{N}]+/u).filter(Boolean);

/** Each typed word must begin a word of the service. A service whose title has them stands first
 *  in its group, and a group with such a title before the others. */
export function search(asked: string, services: Service[]): Service[] {
  const wanted = words(asked);
  if (!wanted.length) return services;
  const score = (s: Service, c: Capability): number => {
    const title = words(c.title), more = words(`${s.name} ${c.does} ${c.id}`);
    let sum = 0;
    for (const w of wanted) {
      if (title.some((t) => t.startsWith(w))) sum += 2;
      else if (more.some((t) => t.startsWith(w))) sum += 1;
      else return 0;
    }
    return sum;
  };
  return services
    .map((s) => {
      const hits = s.capabilities.map((c) => ({ c, score: score(s, c) })).filter((h) => h.score > 0).sort((a, b) => b.score - a.score);
      return { group: { ...s, capabilities: hits.map((h) => h.c) }, best: hits[0]?.score ?? 0 };
    })
    .filter((g) => g.best > 0)
    .sort((a, b) => b.best - a.best)
    .map((g) => g.group);
}
