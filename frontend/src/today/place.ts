// Where every drop hangs. The bar is the close before: what fell hangs under it, what rose stands
// over it, and the way is as long as the move. The area of a drop is its part of the money.
import type { Drop } from "./day";

export interface Placed {
  drop: Drop;
  x: number;
  y: number;
  r: number;
  /** The bar it belongs to. */
  bar: number;
}

export interface Scene {
  width: number;
  height: number;
  bars: { y: number; from: number; to: number }[];
  drops: Placed[];
  /** The height of the words beside a drop, and the room of one drop from side to side. */
  words: number;
  pitch: number;
  /** Where the line stands that says what the bar is, and how wide it may be: beside the bar, or under everything. */
  says: { y: number; wide: number };
}

const NARROW = 700, IN_A_ROW = 4;
/** A move of this many percent uses the whole way. A smaller day looks smaller. */
const LEAST_WAY = 2;
/** A drop never lies in the bar: its neck stays to be seen. */
const NECK = 16;
/** The line about the bar: its width, its height, its distance from the bar. */
const SAYS = { wide: 236, half: 120, high: 20, off: 12 };
/** On a low screen the ways become shorter first, then the drops smaller. Under this it is no picture. */
const LEAST = 0.2, STEP = 0.05;

/** `mine`: the person's own money hangs larger than the markets of others. `tall`: the room above the
 *  foot of the screen. A phone scrolls, so there the picture keeps its size. */
export function placeDrops(drops: Drop[], width: number, mine = true, tall = Infinity): Scene {
  let scene = place(drops, width, mine, 1);
  for (let k = 1 - STEP; width >= NARROW && scene.height > tall && k >= LEAST; k -= STEP) scene = place(drops, width, mine, k);
  return scene;
}

function place(drops: Drop[], width: number, mine: boolean, k: number): Scene {
  const narrow = width < NARROW, each = narrow ? IN_A_ROW : Math.max(1, drops.length);
  const pitch = Math.min(width / each, 176), largest = (narrow ? pitch * (mine ? 0.4 : 0.32) : Math.min(mine ? 62 : 44, pitch * 0.4)) * (0.25 + 0.75 * k);
  const way = k * (mine ? (narrow ? 76 : 138) : narrow ? 48 : 76), words = narrow || mine ? 70 : 60, edge = narrow ? 32 : 34;
  const most = Math.max(...drops.map((d) => d.part), 0.01);
  const far = way / Math.max(LEAST_WAY, ...drops.map((d) => Math.abs(d.move ?? 0)));
  const size = (part: number) => Math.max(5, largest * Math.sqrt(Math.max(0, part) / most));
  const bars: Scene["bars"] = [], placed: Placed[] = [];
  let top = 0;
  for (let from = 0; from < drops.length; from += each) {
    const row = drops.slice(from, from + each), left = (width - row.length * pitch) / 2;
    const reach = row.map((d) => { const move = d.move ?? 0; return { up: move > 0 ? NECK + move * far + 2 * size(d.part) + words : 0, down: move <= 0 ? NECK - move * far + 2 * size(d.part) + words : 0 }; });
    const bar = top + Math.max(edge, ...reach.map((w) => w.up));
    bars.push({ y: bar, from: Math.max(4, left + pitch * 0.12), to: Math.min(width - 4, left + row.length * pitch - pitch * 0.12) });
    row.forEach((drop, n) => {
      const move = drop.move ?? 0, r = size(drop.part);
      placed.push({ drop, r, bar, x: left + (n + 0.5) * pitch, y: bar + (move > 0 ? -1 : 1) * (NECK + Math.abs(move) * far + r) });
    });
    top = bar + Math.max(edge, ...reach.map((w) => w.down));
  }
  // On the side where no drop is, as far as the line reaches. Else in two lines across from the first
  // drop, and where that is too narrow, under all of it.
  const { wide, half, high, off } = SAYS, first = bars[0]?.y ?? 0;
  const beside = (all: Placed[], lines: number) => (all.every((p) => p.y > p.bar) ? first - off - lines * high : all.every((p) => p.y < p.bar) ? first + off : null);
  const one = beside(placed.slice(0, Math.min(each, Math.ceil(wide / pitch))), 1), two = pitch * 0.88 >= half ? beside(placed.slice(0, 1), 2) : null;
  const under = one === null && two === null;
  return { width, height: Math.ceil(top) + (under ? high + off : 0), bars, drops: placed, words, pitch, says: { y: one ?? two ?? top + off, wide: one === null && two !== null ? half : wide } };
}
