// The guide as a piece of land. Each feature is a hill, as high as the number of services that stand
// behind it, and one route goes over them in the order of a day. Without three.js.
import { DEEP, WIDE, type Point3 } from "../land/view";
import type { Feature } from "../tour/features";

export interface Stage { name: string; from: number; to: number }
export interface Spot { x: number; z: number; count: number }

const STAGES: [string, string[]][] = [
  ["In the morning", ["day", "market", "sectors", "news"]],
  ["Before a trade", ["find", "share", "evidence", "size"]],
  ["What you own", ["portfolio", "build", "goals", "tax", "options"]],
  ["Trying it out", ["test", "practice", "journal"]],
  ["Handing it over", ["gym"]],
];
const LANES = 3, SIDE = 0.075, WAVE = 0.055;
/** How wide a hill is. The next place is further away than this. */
const REACH = 1.0;
export const TALLEST = 2.1, UNDER = 0.4;

/** The services of a feature that are in this Finbuzz. */
export const countOf = (f: Feature) => f.services.filter((s) => s.there).length;

/** The parts of the day along the route. A feature that nobody placed belongs to the part before it. */
export function stagesOf(features: Feature[]): Stage[] {
  const made: Stage[] = [];
  features.forEach(({ key }, n) => {
    const name = STAGES.find(([, keys]) => keys.includes(key))?.[0] ?? made.at(-1)?.name ?? STAGES[0]![0];
    if (made.at(-1)?.name === name) made.at(-1)!.to = n;
    else made.push({ name, from: n, to: n });
  });
  return made;
}

/** The places in three lanes, to the right, back, and to the right again, from the front of the
 *  land to its far edge. Every second one stands a little further up, so that names have room. */
export function spotsOf(counts: number[]): Spot[] {
  const many = counts.length, lanes = Math.min(LANES, Math.ceil(many / 3)) || 1, made: Spot[] = [];
  for (let lane = 0, n = 0; lane < lanes; lane++) {
    const here = Math.ceil((many - n) / (lanes - lane));
    for (let k = 0; k < here; k++, n++) {
      const t = here > 1 ? k / (here - 1) : 0.5, across = SIDE + t * (1 - 2 * SIDE);
      const u = lane % 2 ? 1 - across : across, v = lanes > 1 ? 0.85 - (lane * 0.7) / (lanes - 1) : 0.5;
      made.push({ x: (u - 0.5) * WIDE, z: (v - 0.5 + (k % 2 ? -WAVE : WAVE)) * DEEP, count: counts[n]! });
    }
  }
  return made;
}

/** The height in services at any point. At a place it is exactly its number: the weight of each hill
 *  takes into account what its neighbours add to it. */
export function landOf(spots: Spot[]): (x: number, z: number) => number {
  const near = (a: { x: number; z: number }, x: number, z: number) => Math.exp(-((a.x - x) ** 2 + (a.z - z) ** 2) / REACH ** 2);
  const weights = solved(spots.map((p) => spots.map((q) => near(q, p.x, p.z))), spots.map((p) => p.count));
  return (x, z) => spots.reduce((sum, p, n) => sum + weights[n]! * near(p, x, z), 0);
}

function solved(rows: number[][], right: number[]): number[] {
  const a = rows.map((r, n) => [...r, right[n]!]), many = a.length;
  for (let n = 0; n < many; n++) {
    let best = n;
    for (let k = n + 1; k < many; k++) if (Math.abs(a[k]![n]!) > Math.abs(a[best]![n]!)) best = k;
    [a[n], a[best]] = [a[best]!, a[n]!];
    for (let k = n + 1; k < many; k++) {
      const part = a[k]![n]! / a[n]![n]!;
      for (let c = n; c <= many; c++) a[k]![c]! -= part * a[n]![c]!;
    }
  }
  const found = new Array<number>(many).fill(0);
  for (let n = many - 1; n >= 0; n--) found[n] = (a[n]![many]! - a[n]!.slice(n + 1, many).reduce((sum, v, k) => sum + v * found[n + 1 + k]!, 0)) / a[n]![n]!;
  return found;
}

export interface Step { x: number; z: number; /** How far along: 2.5 is half way from the third place to the fourth. */ at: number }

/** The route through all places in fine steps: a curve that goes through each. */
export function routeOf(spots: Spot[], fine = 14): Step[] {
  const made: Step[] = [], at = (n: number) => spots[Math.min(spots.length - 1, Math.max(0, n))]!;
  for (let n = 0; n < spots.length - 1; n++) {
    const [p, a, b, q] = [at(n - 1), at(n), at(n + 1), at(n + 2)];
    for (let k = 0; k < fine; k++) {
      const t = k / fine, t2 = t * t, t3 = t2 * t;
      const one = (p: number, a: number, b: number, q: number) => 0.5 * (2 * a + (b - p) * t + (2 * p - 5 * a + 4 * b - q) * t2 + (3 * a - p - 3 * b + q) * t3);
      made.push({ x: within(one(p.x, a.x, b.x, q.x), WIDE), z: within(one(p.z, a.z, b.z, q.z), DEEP), at: n + t });
    }
  }
  const end = spots.at(-1);
  if (end) made.push({ x: end.x, z: end.z, at: spots.length - 1 });
  return made;
}
const within = (v: number, size: number) => Math.min(size * 0.49, Math.max(-size * 0.49, v));

export const scaleOf = (counts: number[]) => TALLEST / Math.max(1, ...counts);

export function cornersOf(spots: Spot[], scale: number): Point3[] {
  return [
    ...spots.map((p) => [p.x, p.count * scale, p.z] as Point3),
    ...[-1, 1].flatMap((x) => [-1, 1].flatMap((z) => [[(x * WIDE) / 2, 0, (z * DEEP) / 2], [(x * WIDE) / 2, -UNDER, (z * DEEP) / 2]] as Point3[])),
  ];
}

/** A name on one line or two of about the same length. */
export function wrapped(name: string, most = 15): string[] {
  if (name.length <= most) return [name];
  const words = name.split(" ");
  let best = [name], worst = Infinity;
  for (let k = 1; k < words.length; k++) {
    const two = [words.slice(0, k).join(" "), words.slice(k).join(" ")], long = Math.max(...two.map((t) => t.length));
    if (long < worst) { worst = long; best = two; }
  }
  return best;
}

// ---------- Where one has been ----------

const BEEN = "finbuzz.guide.been";
/** The features whose pages were opened in this browser. Only their short names, which are public. */
export function been(): string[] {
  try {
    const held: unknown = JSON.parse(localStorage.getItem(BEEN) ?? "[]");
    return Array.isArray(held) ? held.filter((k): k is string => typeof k === "string") : [];
  } catch {
    return [];
  }
}
export function wasAt(key: string): void {
  try {
    localStorage.setItem(BEEN, JSON.stringify([...new Set([...been(), key])]));
  } catch {
    // A browser that keeps nothing begins anew each time.
  }
}
