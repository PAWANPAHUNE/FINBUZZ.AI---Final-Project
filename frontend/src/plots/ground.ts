// What a person owns as land. A plot is as large as its part of the money and as high as its gain on
// paper; what is under water was bought for more. From straight above it is an exact treemap.
// Without three.js: the scene, the flat plan and the tests read the same sums.
import type { Answer } from "../api/types";
import { rowsOf, words } from "../workspaces/cells";
import { limitsOf } from "../workspaces/Limits";
import { DEEP, UNDER, WIDE, type Point3 } from "../land/view";

export interface Plot {
  key: string;
  /** Percent of all the money, as the service gives it. */
  share: number;
  /** Value less what was paid. Null: nobody said what was paid; then the plot lies level and says so. */
  gain: number | null;
}
export interface Rect { x: number; z: number; wide: number; deep: number }
/** So many plots side by side, across the free land or down it. */
export interface Row { count: number; across: boolean }
export interface Fence {
  /** The most that one holding may be, in percent. */
  most: number;
  own: boolean;
}

export const CASH = "Cash", TALLEST = 2.7;
const STEPS = [1, 2, 5];
const MOST_LINES = 8;

/** The holdings of an answer of the portfolio service, the largest first, and the cash at the end. */
export function plotsOf(answer: Answer): Plot[] {
  const held = rowsOf(answer, "Holdings").filter((r) => r.Share !== null).map((r) => ({ key: words(r.Symbol), share: Number(r.Share), gain: r["Gain on paper"] == null ? null : Number(r["Gain on paper"]) }));
  const cash = rowsOf(answer, "Sectors").find((r) => r.Sector === "cash");
  return [...held.sort((a, b) => b.share - a.share), { key: CASH, share: Math.max(0, Number(cash?.Share ?? 0)), gain: 0 }];
}

/** The limit for one holding, as the person set it or as many people use it. */
export function fenceOf(answer: Answer): Fence | null {
  const found = limitsOf(answer).find((l) => l.limit.what === "one_holding" && l.limit.most !== null);
  return found ? { most: Number(found.limit.most), own: answer.data.own_limits === true } : null;
}

/** Which plots lie side by side: rows that keep the plots as square as they can be (Bruls, Huizing
 *  and van Wijk). Kept while a change is tried, so that no plot jumps to another corner. */
export function rowsFor(shares: number[], wide = WIDE, deep = DEEP): Row[] {
  const rows: Row[] = [], all = shares.reduce((a, b) => a + b, 0) || 1, area = (wide * deep) / all;
  let left = [wide, deep] as [number, number], n = 0;
  while (n < shares.length) {
    const across = left[0] < left[1], side = Math.min(...left);
    let count = 1, best = Infinity;
    for (let k = 1; n + k <= shares.length; k++) {
      const row = shares.slice(n, n + k).map((s) => s * area), thick = row.reduce((a, b) => a + b, 0) / side;
      const worst = Math.max(...row.map((a) => (a > 0 ? Math.max(thick / (a / thick), a / thick / thick) : 0)));
      if (worst > best) break;
      best = worst;
      count = k;
    }
    const thick = (shares.slice(n, n + count).reduce((a, b) => a + b, 0) * area) / side;
    left = across ? [left[0], left[1] - thick] : [left[0] - thick, left[1]];
    rows.push({ count, across });
    n += count;
  }
  return rows;
}

/** Each plot in its row. The area of each is its part of the whole, whatever the shares are. */
export function laid(shares: number[], rows: Row[], wide = WIDE, deep = DEEP): Rect[] {
  const made: Rect[] = [];
  let left = shares.reduce((a, b) => a + b, 0), x = -wide / 2, z = -deep / 2, w = wide, d = deep, n = 0;
  for (const { count, across } of rows) {
    const row = shares.slice(n, n + count), sum = row.reduce((a, b) => a + b, 0), part = left > 0 ? sum / left : 0;
    let along = 0;
    for (const s of row) {
      const mine = sum > 0 ? s / sum : 0;
      made.push(across ? { x: x + along * w, z, wide: mine * w, deep: part * d } : { x, z: z + along * d, wide: part * w, deep: mine * d });
      along += mine;
    }
    if (across) { z += part * d; d -= part * d; } else { x += part * w; w -= part * w; }
    left -= sum;
    n += count;
  }
  return made;
}

/** Where the limit crosses a plot that is over it: the ground before it is as large as the limit
 *  allows, what lies beyond is too much. The fence stands across the longer side. */
export function allowed({ wide, deep }: Rect, share: number, fence: Fence | null): { part: number; acrossX: boolean } | null {
  return fence && share > fence.most ? { part: fence.most / share, acrossX: wide >= deep } : null;
}

export interface Heights { low: number; high: number; middle: number; scale: number; floor: number; step: number; levels: number[] }

/** One scale for all plots, with what was paid always in it. */
export function heightsOf(gains: number[]): Heights {
  const low = Math.min(0, ...gains), high = Math.max(0, ...gains), reach = high - low || 1;
  const ten = 10 ** Math.floor(Math.log10(reach / MOST_LINES)), step = (STEPS.find((s) => reach / (s * ten) <= MOST_LINES) ?? 10) * ten;
  const levels: number[] = [], scale = TALLEST / reach, middle = (low + high) / 2;
  for (let k = Math.ceil(low / step); k * step <= high; k++) levels.push(k * step || 0);
  return { low, high, middle, scale, floor: low - UNDER / scale, step, levels };
}

/** The corners that have to be in sight. */
export function cornersOf(rects: Rect[], gains: number[], { middle, scale, floor }: Heights): Point3[] {
  const at: Point3[] = [];
  rects.forEach(({ x, z, wide, deep }, n) => {
    for (const cx of [x, x + wide]) for (const cz of [z, z + deep]) at.push([cx, (gains[n]! - middle) * scale, cz]);
  });
  for (const cx of [-WIDE / 2, WIDE / 2]) for (const cz of [-DEEP / 2, DEEP / 2]) at.push([cx, (floor - middle) * scale, cz], [cx, -middle * scale, cz]);
  return at;
}
