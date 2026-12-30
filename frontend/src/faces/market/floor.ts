/** Where the lamps of the market stand: a floor seen from a little above, filled from the left, so
 *  that the lit ones together read as one part of a whole. */
export interface Lamp { col: number; row: number; x: number; y: number; r: number }

const GAP = 0.62, SIZE = 0.31, BACK = 0.74;
/** How high a lamp that is lit floats over its place on the floor, in its own radius. */
export const LIFT = 1.55;

/** The number of rows that makes the lamps largest in a room of this shape. */
export function floorOf(n: number, wide: number, high: number): Lamp[] {
  if (n < 1 || wide < 1 || high < 1) return [];
  const fits = (rows: number) => {
    const cols = Math.ceil(n / rows);
    return Math.min((wide * 0.97) / cols, high / (GAP * (rows - 1) + SIZE * (LIFT + 2.5)));
  };
  let rows = 1;
  for (let r = 2; r <= Math.min(8, n); r++) if (fits(r) > fits(rows)) rows = r;
  const cols = Math.ceil(n / rows), pitch = fits(rows);
  const used = pitch * (GAP * (rows - 1) + SIZE * (LIFT + 2.5)), top = (high - used) / 2 + pitch * SIZE * (LIFT + 1);
  return Array.from({ length: n }, (_, i) => {
    const col = Math.floor(i / rows), row = i % rows, near = rows > 1 ? BACK + (1 - BACK) * (row / (rows - 1)) : 1;
    return { col, row, x: wide / 2 + (col - (cols - 1) / 2) * pitch * near, y: top + row * pitch * GAP * (0.86 + near * 0.14), r: pitch * SIZE * near };
  }).sort((a, b) => a.row - b.row || a.col - b.col);
}
