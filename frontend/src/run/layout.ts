// Where the things of the run view stand. Wide: the drop at the left, the tools to its right, the
// sources behind them. Narrow: the drop on top, everything it reached in a column under it.
import { isBehind, type Place } from "./scene";

export interface Spot {
  x: number; y: number; r: number;
  /** Where its name ends, for a stream that goes on to the right of it. */
  ends?: number;
  /** Where the longest name of its column could end: only there a stream may turn to another row. */
  lane?: number;
}
export interface LayOut {
  narrow: boolean;
  core: Spot;
  at: Map<string, Spot>;
  /** How many places had no room of their own; they share the spot "more". */
  more: number;
  seat: (id: string) => Spot | undefined;
  /** The stream from one place to another. `core` is the drop. */
  way: (from: string, to: string) => Way | undefined;
  /** The most that a name takes beside its well. */
  name: number;
}

export const NARROW = 820;
/** The least room between two rows: a well, a name and what came. */
export const LOW = 330;
const ROW = 64, ROW_LOW = 50, ROW_NARROW = 56;
/** On a narrow screen one line runs down at the left, and each place hangs on it. */
const TRUNK = 8, HANGS = 42, BEND = 14;
/** The words above the drop on a narrow screen. */
export const WORDS_NARROW = 120;

const CORE_NARROW = 54, FIRST_NARROW = WORDS_NARROW + CORE_NARROW * 1.72 * 2 + 14 + 44;
/** What the column needs on a narrow screen; from the tenth place on they share one. */
export const tallOf = (places: readonly Place[], least = 2) => FIRST_NARROW + (Math.min(9, Math.max(least, rowsOf(places).length)) - 1) * ROW_NARROW + 24;

/** A tool says more than the source behind it; that stands in its details. */
const rowsOf = (places: readonly Place[]) => { const tools = places.filter((p) => !isBehind(p)); return tools.length ? tools : places; };
/** 3, 2, 4, 1, 5 …: the first stands in the middle, and none moves when another one comes. */
const fromTheMiddle = (n: number) => Array.from({ length: n }, (_, k) => k).sort((a, b) => Math.abs(a - (n - 1) / 2) - Math.abs(b - (n - 1) / 2) || a - b);

/** The most that a name takes beside its well; a longer one goes into a second line. */
const NAME = 182, NAME_SMALL = 150, SMALL = 1000;
const about = (name: string) => name.length * 8.6;

/** `long` says how wide a name is written. */
export function layOut(places: readonly Place[], w: number, h: number, long: (name: string) => number = about): LayOut {
  const narrow = w < NARROW, name = w < SMALL ? NAME_SMALL : NAME;
  const at = new Map<string, Spot>();
  let more = 0;
  if (narrow) {
    const r = CORE_NARROW, core = { x: w / 2, y: WORDS_NARROW + r * 1.72 + 14, r }, first = FIRST_NARROW, rows = rowsOf(places);
    const room = Math.max(1, Math.floor((h - first - 22) / ROW_NARROW) + 1), fits = rows.length > room ? room - 1 : rows.length;
    rows.slice(0, fits).forEach((p, k) => at.set(p.id, { x: HANGS, y: first + k * ROW_NARROW, r: 20 }));
    more = rows.length - fits;
    if (more) at.set("more", { x: HANGS, y: first + fits * ROW_NARROW, r: 20 });
    const seat = (id: string) => at.get(id) ?? (rows.some((p) => p.id === id) ? at.get("more") : undefined);
    return { narrow, core, at, more, name, seat, way: (from, to) => { const a = from === "core" ? core : seat(from), b = seat(to); return a && b && hangingWay(a, b); } };
  }
  const isLow = h < LOW, core = { x: Math.max(188, w * 0.205), y: Math.min(h * (isLow ? 0.36 : 0.40), 236), r: Math.min(h * (isLow ? 0.17 : 0.19), 104) };
  const column = (some: Place[], x: number, bend: number) => {
    const r = isLow ? 21 : 27, free = h - 2 * r - 8, rows = Math.max(1, Math.floor(free / (isLow ? ROW_LOW : ROW)) + 1), order = fromTheMiddle(rows), row = rows > 1 ? free / (rows - 1) : 0;
    const fits = some.length > rows ? rows - 1 : some.length, top = (h - (rows - 1) * row) / 2;
    const spot = (n: number): Spot => { const k = rows > 1 ? (n - (rows - 1) / 2) / ((rows - 1) / 2) : 0; return { x: x - bend * k * k, y: top + n * row, r }; };
    some.slice(0, fits).forEach((p, k) => { const s = spot(order[k]!); at.set(p.id, { ...s, ends: s.x + s.r + 12 + Math.min(name, long(p.name)) + 12 }); });
    if (some.length > fits) { more += some.length - fits; at.set("more", at.get("more") ?? spot(order[fits]!)); }
  };
  const tools = places.filter((p) => !isBehind(p)), behind = places.filter(isBehind);
  // Without a tool in between the sources stand nearer.
  // The lane is where the longest name could end, so that nothing moves when one comes.
  const x = w * (w < SMALL ? 0.48 : 0.525), lane = x + 27 + 12 + name + 12;
  column(tools, x, 46);
  const inOrder = [...at.values()].sort((a, b) => a.y - b.y);
  for (const s of inOrder) s.lane = lane;
  column(behind, tools.length ? w * (w < SMALL ? 0.80 : 0.835) : w * 0.60, tools.length ? 0 : 46);
  const seat = (id: string) => at.get(id) ?? (places.some((p) => p.id === id) ? at.get("more") : undefined);
  const isTool = (s: Spot) => inOrder.includes(s);
  const way = (from: string, to: string) => {
    const a = from === "core" ? core : seat(from), b = seat(to);
    if (!a || !b) return undefined;
    if (a !== core && isTool(a) && isTool(b)) return roundWay(a, b);
    if (a !== core) return wayOf(a, b, w);
    return inOrder.length && !isTool(b) ? betweenWay(a, b, inOrder, lane) : curve(a, b, 0.8, 0.7);
  };
  return { narrow, core, at, more, name, seat, way };
}

export interface Way { d: string; /** `under`: it passes behind a name there. */ at: (k: number) => { x: number; y: number; under?: boolean } }

/** The stream between two spots: it leaves and arrives level, or upright on a narrow screen. A name
 *  that stands in the way is passed behind, on a straight piece that is not drawn. */
export function wayOf(a: Spot, b: Spot, w: number): Way {
  if (w < NARROW) return hangingWay(a, b);
  const lane = a.lane ?? a.ends;
  if (a.ends !== undefined && lane! < b.x - b.r - 16) {
    const { ends } = a, on = wayOf({ x: lane!, y: a.y, r: 0 }, b, w);
    return joined([{ far: lane! - a.x, at: (k) => { const x = a.x + (lane! - a.x) * k; return x < ends ? { x, y: a.y, under: true } : { x, y: a.y }; } }, { far: Math.hypot(b.x - lane!, b.y - a.y), at: on.at }],
      lane! > ends ? `M${ends} ${a.y}H${lane}${on.d.slice(on.d.indexOf("C"))}` : on.d);
  }
  return curve(a, b);
}

/** Level at both ends. From the drop it bends late, so that it stays clear of the words under it. */
function curve({ x: ax, y: ay }: Spot, { x: bx, y: by }: Spot, out = 0.5, into = 0.5): Way {
  const c1 = { x: ax + (bx - ax) * out, y: ay }, c2 = { x: ax + (bx - ax) * into, y: by };
  return {
    d: `M${ax} ${ay}C${c1.x} ${c1.y} ${c2.x} ${c2.y} ${bx} ${by}`,
    at: (k) => ({ x: line(k, ax, c1.x, c2.x, bx), y: line(k, ay, c1.y, c2.y, by) }),
  };
}

const line = (k: number, p0: number, p1: number, p2: number, p3: number) => { const m = 1 - k; return m * m * m * p0 + 3 * m * m * k * p1 + 3 * m * k * k * p2 + k * k * k * p3; };

interface Part { far: number; at: Way["at"] }
/** Several pieces as one way, walked at an even pace. */
function joined(parts: Part[], d: string): Way {
  const all = parts.reduce((sum, p) => sum + p.far, 0);
  return { d, at: (k) => {
    let left = Math.max(0, Math.min(1, k)) * all, n = 0;
    while (n < parts.length - 1 && left >= parts[n]!.far) left -= parts[n++]!.far;
    return parts[n]!.at(parts[n]!.far ? Math.min(1, left / parts[n]!.far) : 1);
  } };
}

/** From the drop to a source while tools stand between them: level through the gap between two rows. */
function betweenWay(a: Spot, b: Spot, tools: readonly Spot[], lane: number): Way {
  const first = tools[0]!, last = tools.at(-1)!, gaps = [first.y - first.r - 8, ...tools.slice(1).map((s, n) => (s.y + tools[n]!.y) / 2), last.y + last.r + 8];
  const y = gaps.reduce((best, g) => (Math.abs(g - b.y) + Math.abs(g - a.y) < Math.abs(best - b.y) + Math.abs(best - a.y) ? g : best));
  const x = Math.min(...tools.map((s) => s.x - s.r)) - 6, to = wayOf(a, { x, y, r: 0 }, Infinity), on = wayOf({ x: lane, y, r: 0 }, b, Infinity);
  return joined([
    { far: Math.hypot(x - a.x, y - a.y), at: to.at }, { far: lane - x, at: (k) => ({ x: x + (lane - x) * k, y }) }, { far: Math.hypot(b.x - lane, b.y - y), at: on.at },
  ], `${to.d}H${lane}${on.d.slice(on.d.indexOf("C"))}`);
}

/** From one tool to another of the same column: round the wells between them, at the left. */
function roundWay(a: Spot, b: Spot): Way {
  const out = Math.min(a.x, b.x) - 2.2 * a.r - Math.abs(a.y - b.y) * 0.3;
  return {
    d: `M${a.x} ${a.y}C${out} ${a.y} ${out} ${b.y} ${b.x} ${b.y}`,
    at: (k) => ({ x: line(k, a.x, out, out, b.x), y: line(k, a.y, a.y, b.y, b.y) }),
  };
}

/** Down the line at the left and into the place, so that no drop runs through the places above. */
function hangingWay(a: Spot, b: Spot): Way {
  const down = b.y < a.y ? -1 : 1, isBeside = a.x === b.x, on = b.y - down * BEND, joins = isBeside ? a.y + down * BEND : Math.min(on, FIRST_NARROW - BEND);
  type Point = [number, number];
  const parts: [Point, Point, Point, Point][] = [
    isBeside ? [[a.x, a.y], [TRUNK, a.y], [TRUNK, a.y], [TRUNK, joins]] : [[a.x, a.y], [a.x, a.y + 96], [TRUNK, joins - 64], [TRUNK, joins]],
    [[TRUNK, joins], [TRUNK, joins], [TRUNK, on], [TRUNK, on]],
    [[TRUNK, on], [TRUNK, b.y], [TRUNK, b.y], [b.x, b.y]],
  ];
  // Equal steps along the whole of it, however long its parts are.
  const seen: { x: number; y: number; far: number }[] = [{ x: a.x, y: a.y, far: 0 }];
  for (const [p, q, r, s] of parts) for (let k = 1; k <= 16; k++) {
    const x = line(k / 16, p[0], q[0], r[0], s[0]), y = line(k / 16, p[1], q[1], r[1], s[1]), was = seen.at(-1)!;
    seen.push({ x, y, far: was.far + Math.hypot(x - was.x, y - was.y) });
  }
  const long = seen.at(-1)!.far;
  return {
    d: `M${a.x} ${a.y}${parts.map(([, q, r, s]) => `C${q[0]} ${q[1]} ${r[0]} ${r[1]} ${s[0]} ${s[1]}`).join("")}`,
    at: (k) => {
      const far = k * long, n = Math.max(1, seen.findIndex((p) => p.far >= far)), to = far >= long ? seen.at(-1)! : seen[n]!, from = far >= long ? to : seen[n - 1]!;
      const part = to.far > from.far ? (far - from.far) / (to.far - from.far) : 0;
      return { x: from.x + (to.x - from.x) * part, y: from.y + (to.y - from.y) * part };
    },
  };
}

/** Where the words under the drop begin on a wide screen, and how many lines fit there under their title. */
export function wordsOf({ y, r }: Spot, h: number): { top: number; lines: number } {
  const top = y + r * 1.6 + (h < LOW ? 12 : 26);
  return { top, lines: Math.max(1, Math.min(4, Math.floor((h - top - 30) / (h < LOW ? 24 : 27)))) };
}

/** The figures of the answer around the drop, clockwise from the top. */
export function ringOf(n: number, { x, y, r }: Spot): { x: number; y: number }[] {
  const far = r * 1.6;
  return Array.from({ length: n }, (_, k) => { const a = (k / n) * Math.PI * 2 - Math.PI / 2; return { x: x + Math.cos(a) * far, y: y + Math.sin(a) * far }; });
}
