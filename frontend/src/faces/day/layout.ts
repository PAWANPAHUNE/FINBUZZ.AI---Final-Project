import type { Point, Shape } from "../sectors/metal";
import type { DayView, Story } from "./read";

export interface Bead { story: Story; x: number; y: number }
export interface DayScene { narrow: boolean; height: number; session: { x: number; y: number; long: number; tilt: number; /** How large its words may be, 1 at most. */ fit: number }; beads: Bead[]; opening: { x: number; y: number; r: number }; clock: { x: number; y: number }[]; shapes: Shape[] }

/** The line of time is a thread of quicksilver. The hours of trading are its body and lean the way
 *  the market went. What was told about your shares since then sits on it as gold, each at its hour.
 *  It ends in an empty mould: the next opening. Narrow: the line runs out at the right and goes on
 *  below from the left, as a line of writing does. */
export function dayScene(view: Pick<DayView, "session" | "stories">, width: number, chosen: string): DayScene {
  const narrow = width < 800, way = view.session?.way ?? 0;
  const height = narrow ? 212 : 320, r = narrow ? 36 : 62, lean = way * (narrow ? 5 : 15);
  const a: [number, number] = narrow ? [r + 4, 52 + lean] : [width * 0.04 + r, 146 + lean];
  const b: [number, number] = narrow ? [width - r - 26, 52 - lean] : [width * 0.38 - r, 146 - lean];
  const line = narrow ? 158 : b[1], thin = narrow ? 2.2 : 3;
  const opening = { x: width - (narrow ? 26 : 62), y: line, r: narrow ? 22 : 46 };
  const start = narrow ? 16 : b[0] + r + 52, stop = opening.x - opening.r - (narrow ? 16 : 32);

  // The newest stories, as many as there is room for. Their hours set the place, then they make room.
  const gap = narrow ? 24 : 38, fit = Math.max(1, Math.floor((stop - start) / gap) + 1), shown = view.stories.slice(-fit);
  const first = shown[0]?.at ?? 0, last = shown.at(-1)?.at ?? 0, room = Math.max(last - first, 1);
  const xs = shown.map((s) => start + ((s.at - first) / room) * (stop - start));
  for (let i = 1; i < xs.length; i++) xs[i] = Math.max(xs[i]!, xs[i - 1]! + gap);
  for (let i = xs.length - 1; i >= 0; i--) xs[i] = Math.min(xs[i]!, stop - (xs.length - 1 - i) * gap);

  const shapes: Shape[] = [];
  const road: Point[] = narrow
    ? [[-20, line, thin], [opening.x - opening.r, line, thin]]
    : [[b[0], b[1], 18], [b[0] + r + 22, line, 5], [b[0] + r + 64, line, thin], [opening.x - opening.r, line, thin]];
  if (narrow) shapes.push({ id: "out", path: [[b[0], b[1], 13], [b[0] + r + 8, b[1], 4], [width + 20, b[1], thin]] });
  shapes.push({ id: "road", wait: 120, path: road, from: road.map(() => [road[0]![0], road[0]![1], 4]) });
  if (!narrow) shapes.push({ id: "before", path: [[0, a[1], thin], [a[0] - r - 18, a[1], 4], [a[0], a[1], 18]] });
  shapes.push({ id: "session", path: [[a[0], a[1], r], [b[0], b[1], r]], lift: 1, from: [[a[0], (a[1] + b[1]) / 2, r], [a[0] + 1, (a[1] + b[1]) / 2, r]] });
  const beads = shown.map((story, i) => ({ story, x: xs[i]!, y: line }));
  beads.forEach(({ story, x, y }, i) => {
    const size = (story.link === chosen ? 1.75 : 1) * (narrow ? 6.5 : 12);
    shapes.push({ id: story.link, gold: true, wait: 200 + i * 10, path: [[x, y, size]], from: [[start, y, 0]] });
  });
  const long = b[0] - a[0] + r;
  return {
    narrow, height, beads, opening, shapes,
    session: { x: (a[0] + b[0]) / 2, y: (a[1] + b[1]) / 2, long, fit: Math.min(1, long / (narrow ? 208 : 314)), tilt: Math.atan2(b[1] - a[1], b[0] - a[0]) },
    clock: [{ x: a[0] - r * 0.4, y: a[1] + r }, { x: b[0] + r * 0.4, y: b[1] + r }],
  };
}
