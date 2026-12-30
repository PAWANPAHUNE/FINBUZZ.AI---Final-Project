// Where everything stands in the picture of the harness: what agents use at the left, the Core in the
// middle, the fence, and what is the person's own behind it. One gate goes through: the yes.
export interface Spot { x: number; y: number }
export interface Plan {
  width: number;
  height: number;
  /** Half the width of a well, of the Core and of the drop in the gate. */
  well: number;
  core: Spot & { r: number };
  gate: Spot & { r: number };
  uses: Spot[];
  asks: Spot[];
  never: Spot[];
  /** The fence, as pieces from one end to the other. The gate lies between them. */
  fence: { from: Spot; to: Spot }[];
  heads: { uses: Spot; asks: Spot; never: Spot };
  narrow: boolean;
}

export const NARROW = 700;
const WELL = 23, SMALL_WELL = 21, HEAD = 26;

export function planOf(width: number, tall: number, uses: number, asks: number, never: number): Plan {
  return width < NARROW ? narrow(width, uses, asks, never) : wide(width, Math.max(330, Math.min(470, tall)), uses, asks, never);
}

function wide(width: number, height: number, uses: number, asks: number, never: number): Plan {
  const row = (n: number, many: number, from: number, to: number) => (many === 1 ? (from + to) / 2 : from + ((to - from) * n) / (many - 1));
  const top = HEAD + WELL + 6, foot = height - WELL - 4;
  const right = width * 0.735, fence = width * 0.625, core = { x: width * 0.4, y: height * 0.5, r: Math.min(76, height * 0.18) };
  // The groups at the right share the height by how many each holds.
  const cut = top + ((foot - top - HEAD) * (asks - 0.5)) / Math.max(1, asks + never - 1) + HEAD * 0.35;
  const asksEnd = asks > 1 ? cut - WELL - 12 : top, neverFrom = cut + HEAD + WELL + 6;
  const gate = { x: fence, y: Math.max(top + 22, (top + asksEnd) / 2), r: 27 };
  return {
    width, height, well: WELL, core, gate, narrow: false,
    // An arc that opens towards the Core.
    uses: Array.from({ length: uses }, (_, n) => ({ x: width * (0.185 - 0.035 * Math.sin((Math.PI * n) / Math.max(1, uses - 1))), y: row(n, uses, top, foot) })),
    asks: Array.from({ length: asks }, (_, n) => ({ x: right, y: row(n, asks, top, asksEnd) })),
    never: Array.from({ length: never }, (_, n) => ({ x: right, y: row(n, never, neverFrom, foot) })),
    fence: [{ from: { x: fence, y: 0 }, to: { x: fence, y: gate.y - gate.r - 14 } }, { from: { x: fence, y: gate.y + gate.r + 62 }, to: { x: fence, y: height } }],
    heads: { uses: { x: width * 0.185 + WELL, y: 0 }, asks: { x: right - WELL, y: 0 }, never: { x: right - WELL, y: cut } },
  };
}

/** On a phone it goes from the top to the bottom: used, Core, fence, yours. */
function narrow(width: number, uses: number, asks: number, never: number): Plan {
  const well = SMALL_WELL, line = 92, across = (many: number, y: number) => {
    const first = Math.min(3, many), rows = [first, many - first].filter(Boolean);
    return rows.flatMap((n, r) => Array.from({ length: n }, (_, k) => ({ x: ((k + 0.5) * width) / n, y: y + r * line })));
  };
  const used = across(uses, HEAD + well + 8), core = { x: width / 2, y: Math.max(...used.map((u) => u.y)) + line + 44, r: 50 };
  const gate = { x: width / 2, y: core.y + core.r + 96, r: 23 }, asked = across(asks, gate.y + 128), end = Math.max(gate.y + 60, ...asked.map((a) => a.y)) + 74;
  const closed = across(never, end + HEAD + well + 8);
  return {
    width, height: Math.max(...closed.map((c) => c.y), end) + 74, well, core, gate, narrow: true, uses: used, asks: asked, never: closed,
    fence: [{ from: { x: 0, y: gate.y }, to: { x: gate.x - gate.r - 14, y: gate.y } }, { from: { x: gate.x + gate.r + 14, y: gate.y }, to: { x: width, y: gate.y } }],
    heads: { uses: { x: 0, y: 0 }, asks: { x: 0, y: gate.y + 66 }, never: { x: 0, y: end } },
  };
}

/** The way of a thread: it leaves flat (on a phone: straight down) and arrives so. */
export function wayOf(a: Spot, b: Spot, down = false): [Spot, Spot, Spot, Spot] {
  if (down) { const half = (b.y - a.y) / 2; return [a, { x: a.x, y: a.y + half }, { x: b.x, y: b.y - half }, b]; }
  const half = (b.x - a.x) * 0.52;
  return [a, { x: a.x + half, y: a.y }, { x: b.x - half, y: b.y }, b];
}
export const pathOf = ([a, b, c, d]: [Spot, Spot, Spot, Spot]) => `M${f(a.x)} ${f(a.y)}C${f(b.x)} ${f(b.y)} ${f(c.x)} ${f(c.y)} ${f(d.x)} ${f(d.y)}`;
const f = (n: number) => n.toFixed(1);
export function along([a, b, c, d]: [Spot, Spot, Spot, Spot], k: number): Spot {
  const u = 1 - k, w = [u * u * u, 3 * u * u * k, 3 * u * k * k, k * k * k] as const;
  return { x: a.x * w[0] + b.x * w[1] + c.x * w[2] + d.x * w[3], y: a.y * w[0] + b.y * w[1] + c.y * w[2] + d.y * w[3] };
}
/** The point of a thread at the edge of a round thing. */
export const edge = (of: Spot, toward: Spot, r: number): Spot => { const far = Math.hypot(toward.x - of.x, toward.y - of.y) || 1; return { x: of.x + ((toward.x - of.x) / far) * r, y: of.y + ((toward.y - of.y) / far) * r }; };
