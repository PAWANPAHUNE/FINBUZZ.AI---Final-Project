import type { Dossier, Sum } from "./read";

/** The one scale of the picture: the price and what the business supports, in parts of its height. */
export function scaleOf(view: Pick<Dossier, "price" | "value" | "days">) {
  const seen = [view.price.at, view.value?.high.at, ...view.days.map((d) => d.close)].filter((v): v is number => v != null);
  const top = Math.max(1, ...seen) * 1.12, least = Math.min(...seen);
  // With a ground under it the scale begins at nothing. Without one the price has the whole height.
  const from = view.value || view.days.length < 2 ? 0 : Math.max(0, least - (top - least) * 0.35);
  return (v: number) => (v - from) / (top - from);
}

/** The height of a line of words and the width it takes at the left, in parts of the picture. */
const HIGH = 0.115, WIDE = 0.32;

/** On which side of its line each figure of the band stands: where the price line does not run through
 *  it, and where the two do not meet. */
export function sidesOf(days: Dossier["days"], value: { low: Sum; high: Sum }, part: (v: number) => number): { high: "over" | "under"; low: "over" | "under" } {
  const near = days.slice(0, Math.ceil(days.length * WIDE)).flatMap((d) => (d.close === null ? [] : [part(d.close)]));
  const free = (from: number, to: number) => from >= 0 && to <= 1.02 && !near.some((y) => y > from - 0.02 && y < to + 0.02);
  const top = part(value.high.at), floor = part(value.low.at), room = top - floor;
  const high = free(top, top + HIGH) || room < HIGH * 1.2 || !free(top - HIGH, top) ? "over" : "under";
  const taken = high === "under" ? HIGH * 2 : HIGH;
  const low = room > taken * 1.1 && (free(floor, floor + HIGH) || floor < HIGH) ? "over" : floor >= HIGH ? "under" : "over";
  return { high, low };
}

/** Whether the words at the end of the price line stand over the last price or under it. */
export function endOf(days: Dossier["days"], part: (v: number) => number): "over" | "under" {
  const last = days.at(-1)?.close;
  if (last == null) return "over";
  const y = part(last), near = days.slice(Math.floor(days.length * 0.86)).flatMap((d) => (d.close === null ? [] : [part(d.close)]));
  const inWay = (from: number, to: number) => near.filter((v) => v > from && v < to).length;
  return y - HIGH * 1.5 > 0 && inWay(y + 0.03, y + HIGH * 1.6) > inWay(y - HIGH * 1.6, y - 0.03) ? "under" : "over";
}
