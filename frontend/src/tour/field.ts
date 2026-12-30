// The land of the relief: exact at every sector and week, drawn through in between, never above or
// below the figures beside it. The relief in three dimensions and the flat map both read this.

/** What /api/tour/relief says. */
export interface Sector {
  symbol: string;
  name: string;
  /** Its gain over 63 trading days less that of the Nifty 50, for each week. Null: no price. */
  ahead: (number | null)[];
}
export interface ReliefData {
  status: "ok" | "stale" | "none";
  reason: string;
  run: string | null;
  day: string | null;
  weeks: string[];
  sectors: Sector[];
  left_out: string[];
  sources: string[];
  retrieved_at: string | null;
  made_up: boolean;
}

/** A sector and a week, by their places in the data. */
export interface Place { sector: number; week: number }

export interface Land {
  sectors: number;
  weeks: number;
  /** The figure at a place, or NaN. */
  at: (sector: number, week: number) => number;
  /** The height at any point between, or NaN beside a week without a price. */
  height: (u: number, v: number) => number;
  low: number;
  high: number;
  /** The distance of two contour lines, a round number. */
  step: number;
  /** The round heights that have a line, 0 among them. */
  levels: number[];
  /** How steep the course of a sector is at a week, in figures for one week. */
  slope: (sector: number, week: number) => number;
}

const STEPS = [0.5, 1, 2, 5, 10, 20, 50, 100];
const MOST_LINES = 12;

export function landOf(rows: (number | null)[][]): Land {
  const weeks = rows[0]?.length ?? 0;
  const values = rows.map((r) => r.map((v) => v ?? NaN));
  const known = values.flat().filter((v) => !Number.isNaN(v));
  // The level of the Nifty 50 always belongs to the picture.
  const low = Math.min(0, ...known), high = Math.max(0, ...known);
  const step = STEPS.find((s) => (high - low) / s <= MOST_LINES) ?? 200;
  const levels: number[] = [];
  for (let k = Math.ceil(low / step); k * step <= high; k++) levels.push(k * step || 0);
  const slopes = values.map(slopesOf);
  const along = (i: number, v: number): number => {
    const j = Math.min(weeks - 2, Math.max(0, Math.floor(v))), t = v - j, row = values[i]!, m = slopes[i]!;
    if (weeks === 1) return row[0]!;
    if (t === 0) return row[j]!;
    if (t === 1) return row[j + 1]!;
    const a = row[j]!, b = row[j + 1]!, t2 = t * t, t3 = t2 * t;
    return (2 * t3 - 3 * t2 + 1) * a + (t3 - 2 * t2 + t) * m[j]! + (3 * t2 - 2 * t3) * b + (t3 - t2) * m[j + 1]!;
  };
  return {
    sectors: rows.length, weeks, low, high, step, levels,
    at: (i, j) => values[i]?.[j] ?? NaN,
    slope: (i, j) => slopes[i]?.[j] ?? 0,
    height: (u, v) => {
      const i = Math.min(rows.length - 1, Math.max(0, Math.floor(u))), t = u - i;
      if (t === 0) return along(i, v);
      const s = t * t * (3 - 2 * t);
      return (1 - s) * along(i, v) + s * along(i + 1, v);
    },
  };
}

/** Slopes of Fritsch and Carlson: the curve goes through every figure and never past one. */
function slopesOf(row: number[]): number[] {
  const rises = row.slice(1).map((v, j) => v - row[j]!);
  return row.map((_, j) => {
    const a = rises[j - 1] ?? NaN, b = rises[j] ?? NaN;
    // Beside a hole and at both ends the one known side decides.
    if (Number.isNaN(a) || Number.isNaN(b)) return Number.isNaN(a) ? (Number.isNaN(b) ? 0 : b) : a;
    return a * b <= 0 ? 0 : (2 * a * b) / (a + b);
  });
}

// ---------- Contour lines ----------

export type Point = [number, number];

export interface Fine {
  /** Heights, line by line along the weeks. */
  values: Float64Array;
  across: number;
  down: number;
  /** Fine steps for one sector and for one week. */
  perSector: number;
  perWeek: number;
}

export function fineOf(land: Land, perSector: number, perWeek: number): Fine {
  const across = (land.sectors - 1) * perSector + 1, down = (land.weeks - 1) * perWeek + 1;
  const values = new Float64Array(across * down);
  for (let y = 0; y < down; y++) for (let x = 0; x < across; x++) values[y * across + x] = land.height(x / perSector, y / perWeek);
  return { values, across, down, perSector, perWeek };
}

/** The lines at one height, in sectors and weeks. A closed one ends where it begins. */
export function contour(fine: Fine, level: number): Point[][] {
  return joined(fine, level, (x, y) => (x < 0 || y < 0 || x >= fine.across || y >= fine.down ? NaN : fine.values[y * fine.across + x]!), 0);
}

/** The outlines of all land at or above a height, closed along the edges, for an even-odd fill. */
export function above(fine: Fine, level: number): Point[][] {
  const UNDER = -1e12;
  return joined(fine, level, (x, y) => {
    const v = x < 0 || y < 0 || x >= fine.across || y >= fine.down ? NaN : fine.values[y * fine.across + x]!;
    return Number.isNaN(v) ? UNDER : v;
  }, 1);
}

/** Marching squares. Each crossing is named by the edge it lies on, so that pieces find each other. */
function joined(fine: Fine, level: number, at: (x: number, y: number) => number, rim: number): Point[][] {
  const wide = fine.across + 2;
  const next = new Map<number, number>(), points = new Map<number, Point>();
  const cross = (x: number, y: number, flat: boolean): number => {
    const name = ((y + 1) * wide + x + 1) * 2 + (flat ? 0 : 1);
    if (!points.has(name)) {
      const a = at(x, y), b = flat ? at(x + 1, y) : at(x, y + 1), t = (level - a) / (b - a);
      const px = flat ? x + t : x, py = flat ? y : y + t;
      points.set(name, [clamp(px, fine.across - 1) / fine.perSector, clamp(py, fine.down - 1) / fine.perWeek]);
    }
    return name;
  };
  for (let y = -rim; y < fine.down - 1 + rim; y++) {
    for (let x = -rim; x < fine.across - 1 + rim; x++) {
      const nw = at(x, y), ne = at(x + 1, y), se = at(x + 1, y + 1), sw = at(x, y + 1);
      if (Number.isNaN(nw + ne + se + sw)) continue;
      const kind = (nw >= level ? 8 : 0) | (ne >= level ? 4 : 0) | (se >= level ? 2 : 0) | (sw >= level ? 1 : 0);
      if (kind === 0 || kind === 15) continue;
      const n = () => cross(x, y, true), s = () => cross(x, y + 1, true), w = () => cross(x, y, false), e = () => cross(x + 1, y, false);
      // The land above lies always on the same side, so every piece goes on where one ended.
      const go = (from: number, to: number) => next.set(from, to);
      const middle = (nw + ne + se + sw) / 4 >= level;
      switch (kind) {
        case 1: go(w(), s()); break;
        case 2: go(s(), e()); break;
        case 3: go(w(), e()); break;
        case 4: go(e(), n()); break;
        case 5: if (middle) { go(w(), n()); go(e(), s()); } else { go(w(), s()); go(e(), n()); } break;
        case 6: go(s(), n()); break;
        case 7: go(w(), n()); break;
        case 8: go(n(), w()); break;
        case 9: go(n(), s()); break;
        case 10: if (middle) { go(n(), e()); go(s(), w()); } else { go(n(), w()); go(s(), e()); } break;
        case 11: go(n(), e()); break;
        case 12: go(e(), w()); break;
        case 13: go(e(), s()); break;
        case 14: go(s(), w()); break;
      }
    }
  }
  const lines: Point[][] = [];
  const follow = (start: number) => {
    const line = [points.get(start)!];
    for (let now = next.get(start); now !== undefined; ) {
      line.push(points.get(now)!);
      const then = next.get(now);
      next.delete(now);
      if (now === start) break;
      now = then;
    }
    next.delete(start);
    if (line.length > 1) lines.push(line);
  };
  const ends = new Set(next.values());
  for (const start of [...next.keys()]) if (!ends.has(start) && next.has(start)) follow(start);
  while (next.size) follow(next.keys().next().value!);
  return lines;
}

const clamp = (v: number, most: number) => Math.min(most, Math.max(0, v));

// ---------- Colours ----------

/** Which tint a height has: -1 the deepest below the Nifty 50, 1 the highest above it. It changes
 *  only at a contour line. */
export function tint(land: Land, height: number): number {
  const lines = Math.max(1, Math.ceil(Math.max(land.high, -land.low) / land.step));
  const band = Math.floor(height / land.step);
  const from = height >= 0 ? band + 1 : band;
  return Math.max(-1, Math.min(1, from / lines));
}

// ---------- Where a person points ----------

export interface Ray { from: [number, number, number]; to: [number, number, number] }

/** The first point of the land on a line of sight, in sectors and weeks. `y` is a figure. */
export function hit(land: Land, ray: Ray, looks = 400): { u: number; v: number } | null {
  let before: { over: number; t: number } | null = null;
  const point = (t: number) => ray.from.map((a, n) => a + (ray.to[n]! - a) * t) as [number, number, number];
  const over = (t: number) => {
    const [u, y, v] = point(t);
    if (u < 0 || v < 0 || u > land.sectors - 1 || v > land.weeks - 1) return NaN;
    return y - land.height(u, v);
  };
  for (let n = 0; n <= looks; n++) {
    const t = n / looks, now = over(t);
    if (Number.isNaN(now)) { before = null; continue; }
    if (now <= 0) {
      let a = before ? before.t : t, b = t;
      for (let k = 0; k < 20; k++) { const m = (a + b) / 2; if (over(m) > 0) a = m; else b = m; }
      const [u, , v] = point(b);
      return { u, v };
    }
    before = { over: now, t };
  }
  return null;
}

/** The place whose figure lies nearest to a point, or null beside a week without one. */
export function nearest(land: Land, u: number, v: number): Place | null {
  const sector = Math.round(clamp(u, land.sectors - 1)), week = Math.round(clamp(v, land.weeks - 1));
  return Number.isNaN(land.at(sector, week)) ? null : { sector, week };
}

/** One step from a place, over weeks without a figure. Stays where it is at the edge. */
export function step(land: Land, from: Place, bySector: number, byWeek: number): Place {
  for (let k = 1; ; k++) {
    const sector = from.sector + bySector * k, week = from.week + byWeek * k;
    if (sector < 0 || week < 0 || sector >= land.sectors || week >= land.weeks) return from;
    if (!Number.isNaN(land.at(sector, week))) return { sector, week };
  }
}

/** The highest or the lowest figure of one week. */
export function extreme(land: Land, week: number, way: 1 | -1): Place | null {
  let best: Place | null = null;
  for (let sector = 0; sector < land.sectors; sector++) {
    const v = land.at(sector, week);
    if (!Number.isNaN(v) && (!best || v * way > land.at(best.sector, week) * way)) best = { sector, week };
  }
  return best;
}
