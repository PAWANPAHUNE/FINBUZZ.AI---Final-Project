/** Pieces without a hole. A line never goes on over a figure that is not known. */
export function pieces<T extends { n: number }>(points: T[]): T[][] {
  const found: T[][] = [];
  for (const p of points) {
    const last = found.at(-1);
    if (last && last.at(-1)!.n === p.n - 1) last.push(p);
    else found.push([p]);
  }
  return found;
}
