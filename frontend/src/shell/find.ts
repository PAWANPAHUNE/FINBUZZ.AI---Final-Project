import type { Service } from "../api/types";
import type { IconName } from "../lib/Icon";
import { FAMILIES, FOOT, HIDDEN, PLACES, SET } from "./menu";

export interface Found {
  to: string;
  name: string;
  about: string;
  icon: IconName;
}

const MOST = 12;
/** Every page once: a place that is its own first page is found under the name of the place. */
const PAGES = [
  ...PLACES.map((page) => ({ page, place: "" })),
  ...PLACES.flatMap((p) => p.pages.filter((page) => page.to !== p.to).map((page) => ({ page, place: p.name }))),
  ...[...FOOT, ...HIDDEN].map((page) => ({ page, place: "" })),
  ...SET.pages.filter((page) => !FOOT.some((f) => f.to === page.to)).map((page) => ({ page, place: SET.name })),
];
const words = (text: string) => text.toLowerCase().split(/[^\p{L}\p{N}]+/u).filter(Boolean);

/** Pages and services for what was typed. Each typed word must begin a word of what is found; a
 *  hit in the name stands before one in the description. */
export function find(typed: string, services: Service[]): Found[] {
  const asked = words(typed);
  if (!asked.length) return [];
  const score = (name: string, more: string): number => {
    const inName = words(name), inMore = words(more);
    let sum = 0;
    for (const word of asked) {
      if (inName.some((w) => w.startsWith(word))) sum += 2;
      else if (inMore.some((w) => w.startsWith(word))) sum += 1;
      else return 0;
    }
    return sum;
  };
  const families = Object.entries(FAMILIES).filter(([names]) => score(names, "")).flatMap(([, ids]) => ids);
  const found: (Found & { score: number })[] = [
    ...PAGES.map(({ page, place }) => ({
      to: page.to, name: page.name, about: place ? `Page in ${place}` : "Page", icon: page.icon, score: score(page.name, `${place} ${page.also ?? ""}`) * 1.5,
    })),
    ...services.flatMap((s) => s.capabilities.map((c): Found & { score: number } => ({
      to: `/app/c/${c.id}`, name: c.title, about: `${s.name}. ${c.does}`, icon: "services",
      score: Math.max(score(c.title, `${s.name} ${c.does} ${c.id}`), families.some((f) => c.id.startsWith(f)) ? 1.5 : 0),
    }))),
  ];
  return found.filter((f) => f.score > 0).sort((a, b) => b.score - a.score).slice(0, MOST)
    .map(({ score: _, ...rest }) => rest);
}
