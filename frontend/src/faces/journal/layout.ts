import type { Point, Shape } from "../sectors/metal";
import type { Trade } from "./read";

export interface StoryScene {
  narrow: boolean; height: number;
  /** Where the plan ends and the trade begins, and where it is over. */
  from: number; to: number; y: (price: number) => number;
  idea: { x: number; y: number; r: number }; labels: number; shapes: Shape[];
}

const curve = (a: readonly [number, number], b: readonly [number, number], thick: readonly [number, number], parts: number): Point[] =>
  Array.from({ length: parts + 1 }, (_, i) => {
    const k = i / parts, s = k * k * (3 - 2 * k);
    return [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * s, thick[0] + (thick[1] - thick[0]) * Math.min(1, k * 1.6)];
  });

/** The idea is a drop of gold. The plan leaves it as threads: target, purchase, stop. The price runs
 *  through them as quicksilver, from the purchase to the sale. */
export function storyScene(t: Trade, width: number, given = 0): StoryScene {
  const narrow = width < 800, height = given || (narrow ? 320 : 410), top = narrow ? 34 : 44, foot = narrow ? 48 : 60;
  const all = [t.target, t.buy, t.stop, t.entry, t.exit, t.worst, t.best, ...t.path].flatMap((p) => (p ? [p.at] : []));
  const high = Math.max(...all), low = Math.min(...all), room = Math.max(high - low, high * 0.001, 1e-6);
  const y = (price: number) => top + ((high - price) / room) * (height - top - foot);
  // Before the purchase the empty mould stands behind the words of its line.
  const from = width * (narrow ? (t.entry ? 0.36 : 0.66) : 0.42), to = narrow ? width - 22 : width * 0.76;
  const start = t.entry ?? t.buy ?? t.stop ?? t.target;
  const idea = { x: narrow ? 20 : width * 0.075, y: start ? y((t.buy ?? start).at) : height / 2, r: narrow ? 17 : 34 };
  const bend = narrow ? width * 0.2 : width * 0.21, thin = narrow ? 1.5 : 1.9, root = narrow ? 5 : 10;

  const shapes: Shape[] = [{ id: "idea", gold: true, path: [[idea.x, idea.y, idea.r]] }];
  const thread = (id: string, price: number, until: number) => {
    const path: Point[] = [...curve([idea.x, idea.y], [bend, y(price)], [root, thin], 13), [until, y(price), thin]];
    shapes.push({ id, gold: true, path, from: path.map(() => [idea.x, idea.y, thin]) });
  };
  if (t.target) thread("target", t.target.at, to);
  if (t.stop) thread("stop", t.stop.at, to);
  if (t.buy) thread("buy", t.buy.at, t.entry ? from - (narrow ? 9 : 13) : from - 17);

  if (t.entry) {
    const a = [from, y(t.entry.at)] as const, drop = narrow ? 9 : 13;
    shapes.push({ id: "entry", wait: 180, path: [[a[0], a[1], drop]] });
    const end = t.exit ?? t.path.at(-1);
    if (end) {
      const b = [to, y(end.at)] as const, stream = narrow ? 3.4 : 5;
      if (t.path.length > 1) {
        const days = thinned(t.path.map((p) => p.at), 26);
        const path: Point[] = [[a[0], a[1], stream], ...days.map((p, i): Point => [a[0] + ((i + 0.5) / days.length) * (b[0] - a[0]), y(p), stream * 0.7]), [b[0], b[1], stream]];
        shapes.push({ id: "price", wait: 240, path, from: path.map(() => [a[0], a[1], 0]) });
      } else {
        // Nobody told the days between. Single drops lead from one to the other, no line.
        const beads = narrow ? 9 : 13;
        for (const [i, [x, high]] of curve(a, b, [1, 1], beads + 1).entries())
          if (i && b[0] - x > drop * 1.35 + (narrow ? 10 : 20)) shapes.push({ id: `between ${i}`, wait: 200 + i * 8, path: [[x, high, stream]], from: [[a[0], a[1], 0]] });
      }
      if (t.exit) shapes.push({ id: "exit", wait: 300, path: [[b[0], b[1], drop * 1.35]], from: [[a[0], a[1], 0]] });
    }
  }
  return { narrow, height, from, to, y, idea, labels: bend, shapes };
}

const thinned = (all: number[], most: number) => (all.length <= most ? all : Array.from({ length: most }, (_, i) => all[Math.round((i / (most - 1)) * (all.length - 1))]!));
