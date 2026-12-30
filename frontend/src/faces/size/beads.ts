export const GAP = 7;
/** Larger than this a drop says less about "how many". */
const LARGEST = 92;

/** How many drops stand in a row, and how large each is, so that `n` of them fill the room best. */
export function beadsIn(n: number, width: number, height: number): { across: number; side: number } {
  let best = { across: Math.max(1, Math.ceil(Math.sqrt(n * 3.6))), side: 0 };
  if (!height || !width) return best;
  for (let across = 1; across <= n; across++) {
    const down = Math.ceil(n / across);
    const side = Math.floor(Math.min(LARGEST, (width - GAP * (across - 1)) / across, (height - GAP * (down - 1)) / down));
    if (side >= best.side) best = { across, side };
  }
  return best;
}
