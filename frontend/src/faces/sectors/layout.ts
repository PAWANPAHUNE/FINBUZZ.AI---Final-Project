import type { Point, Shape } from "./metal";
import type { Sector, Span } from "./read";

export interface Spot { name: string; /** Middle of its lane, along the market. */ at: number; x: number; y: number; r: number; way: -1 | 0 | 1 | null; sector: Sector }
export interface Scene { height: number; upright: boolean; level: number; end: number; lane: number; spots: Spot[]; shapes: Shape[] }

/** The market is one body of quicksilver. What beats it is thrown out of it on one side, what stays
 *  behind drips off on the other. Wide: the body lies. Narrow: it stands, and ahead is to the right. */
export function sceneOf(sectors: Sector[], span: Span, width: number, marked: { big: string[]; coming: string[]; chosen: string }, high = 440): Scene {
  // Lying, the names of ten sectors need this much room beside each other.
  const upright = width < 1000;
  // Strongest first in every span: when the span changes, the drops change places.
  const far = (s: Sector) => s.spans[span].apart;
  const order = [...sectors].sort((a, b) => (far(b) ?? -Infinity) - (far(a) ?? -Infinity));
  const n = Math.max(order.length, 1), end = upright ? n * 52 + 16 : width - 96;
  const lane = (end - 16) / n, height = upright ? end : high, size = upright ? 15 : Math.max(17, Math.min(27, high / 16));

  // The space for the way out on each side, shared by the furthest on each side.
  const most = Math.max(0.01, ...order.map((s) => far(s) ?? 0)), least = Math.max(0.01, ...order.map((s) => -(far(s) ?? 0)));
  const margin = upright ? size + 6 : size + 34, words = upright ? [116, 116] : [size + 58, size + 70], whole = upright ? width : height;
  // On each side the words need room too.
  const need = (scale: number, side: 0 | 1) => Math.max((side ? least : most) * scale + margin, words[side]!);
  const AHEAD = 0, BEHIND = 1;
  let scale = (whole - 2 * margin) / (most + least);
  while (need(scale, AHEAD) + need(scale, BEHIND) > whole && scale > 1e-3) scale *= 0.98;
  const spare = (whole - need(scale, AHEAD) - need(scale, BEHIND)) / 2;
  const level = spare + need(scale, upright ? BEHIND : AHEAD);

  const swing = (along: number, across: number, r: number): Point => (upright ? [across, along, r] : [along, across, r]);
  const outward = upright ? 1 : -1;
  const spots = order.map((sector, i): Spot => {
    const apart = far(sector), at = 8 + lane * (i + 0.5);
    const r = size * (marked.big.includes(sector.name) ? 1 : 0.6) + (sector.name === marked.chosen ? 3 : 0);
    // A drop that is hardly ahead still has to be seen on its side. The least way is the same for all,
    // so that a large drop never stands further out than a sector that did better.
    const away = apart ? Math.sign(apart) * Math.max(Math.abs(apart) * scale, size + 10) : 0;
    const across = level + outward * away;
    return { name: sector.name, sector, at, r, x: upright ? across : at, y: upright ? at : across, way: apart === null ? null : (Math.sign(apart) as -1 | 0 | 1) };
  });

  const thick = upright ? 3.5 : 7;
  const shapes: Shape[] = [{ id: "market", path: [swing(10, level, thick), swing(end - 10, level, thick)], from: [swing(end / 2, level, thick), swing(end / 2, level, thick)] }];
  spots.forEach((s) => {
    if (!s.way) return;
    const to = upright ? s.x : s.y, long = Math.abs(to - level), sign = Math.sign(to - level);
    // The body grows from its middle. Each drop starts when the metal has reached it.
    const off = Math.min(Math.abs(s.at - end / 2) / (end / 2), 0.95), wait = Math.round(560 * (1 - Math.pow(1 - off, 0.25)));
    // The longer the neck, the thinner it is drawn, as with every liquid.
    const thin = Math.max(upright ? 1.2 : 1.6, (upright ? 3.2 : 5.5) - long / 45);
    const on = (k: number, r: number) => swing(s.at, level + sign * k, r);
    // Three round things that flow together: a neck, the drop, and a smaller one where it swells out of its neck.
    const grow = (id: string, path: Point[]) => shapes.push({ id: `${s.name} ${id}`, wait, path, from: path.map(() => swing(s.at, level, 0)) });
    grow("neck", [on(0, thick), on(long * 0.4, thin), on(Math.max(long - s.r, 0), thin * 1.3)]);
    if (long > s.r * 2.4) grow("shoulder", [on(long - s.r * 0.95, s.r * 0.42)]);
    grow("drop", [on(long, s.r)]);
    // It is on its way back: small drops climb beside it, and one is through already.
    if (marked.coming.includes(s.name)) {
      const near = thick + (upright ? 12 : 18), room = long - s.r * (upright ? 2.2 : 1.7) - near, step = upright ? 15 : 24, fit = Math.min(Math.floor(room / step), 2), climb = (j: number, path: Point) =>
        shapes.push({ id: `${s.name} climbs ${j}`, wait: wait + 40 + j * 20, path: [path] });
      for (let j = 0; j <= fit; j++) climb(j, swing(s.at + (upright ? 14 : 27), level + sign * (near + (fit ? room * (1 - j / fit) : 0)), (4.8 - j) * (upright ? 0.75 : 1)));
      climb(3, swing(s.at, level - sign * (upright ? 22 : 33), upright ? 6 : 8.5));
    }
  });
  return { height, upright, level, end, lane, spots, shapes };
}
