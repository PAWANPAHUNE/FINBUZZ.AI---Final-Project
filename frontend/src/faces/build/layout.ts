// Where the slabs and streams stand. Only places and sizes: nothing here is ever shown as a figure.
import type { Plan, Slot, Trade } from "./read";

/** `body`: the height that 100% of the money takes. `band`: the least height of one name. */
export interface Scale { body: number; band: number; gap: number }
const OWN: Scale = { body: 390, band: 50, gap: 6 };
/** Under this a name and its figures stand in one line. */
export const TWO_LINES = 38;
/** With the least gap the middles of two names are then 24 px apart, so each can be hit. */
const ONE_LINE = 22;

export interface Slab { slot: Slot; top: number; height: number; band: number; bandTop: number }
export interface Stream { key: string; trade: Trade | null; side: "buy" | "sell"; path: string; middle: string }

/** The largest scale at which both sides stay inside the room. Without a room: its own. */
export function scaleFor(slots: Slot[], room: number): Scale {
  if (!room || !slots.length) return OWN;
  const n = slots.length, gap = room / n > 40 ? 6 : 2;
  const band = Math.min(OWN.band, Math.max(ONE_LINE, Math.floor((room - gap * (n - 1)) / n * 0.86)));
  const takes = (body: number, of: "now" | "after") => slots.reduce((sum, s) => sum + Math.max((s[of] / 100) * body, band), gap * (n - 1));
  let body = 460;
  while (body > 60 && Math.max(takes(body, "now"), takes(body, "after")) > room) body -= 4;
  return { body, band, gap };
}

function stack(slots: Slot[], of: "now" | "after", { body, band: least, gap }: Scale): Slab[] {
  let y = 0;
  return slots.map((slot) => {
    const height = (slot[of] / 100) * body, band = Math.max(height, least);
    const slab = { slot, height, band, bandTop: y, top: y + (band - height) / 2 };
    y += band + gap;
    return slab;
  });
}

const curve = (from: number, to: number, x0: number, x1: number) => {
  const half = (x0 + x1) / 2;
  return `C ${half},${from} ${half},${to} ${x1},${to}`;
};

export function layout(plan: Plan, total: number | null, room = 0) {
  const slots = [...plan.slots].sort((a, b) => Number(a.symbol === "cash") - Number(b.symbol === "cash") || b.now - a.now);
  const scale = scaleFor(slots, room), BODY = scale.body;
  const left = stack(slots, "now", scale), right = stack(slots, "after", scale);
  const height = Math.max(...[left, right].map((side) => (side.length ? side.at(-1)!.bandTop + side.at(-1)!.band : 0)));

  const cash = slots.find((s) => s.symbol === "cash");
  const shift = cash ? ((cash.after - cash.now) / 100) * BODY : 0;
  const widthOf = (t: Trade) => (total ? (t.value / total) * BODY : 0);
  const flows = (side: "buy" | "sell") => {
    const slabs = side === "sell" ? left : right;
    const list: { key: string; trade: Trade | null; slab: Slab; width: number }[] = plan.trades
      .filter((t) => t.side === side)
      .flatMap((t) => {
        const slab = slabs.find((s) => s.slot.symbol === t.symbol);
        return slab ? [{ key: `${side}-${t.symbol}`, trade: t, slab, width: widthOf(t) }] : [];
      });
    const spare = side === "sell" ? -shift : shift;
    const slab = slabs.find((s) => s.slot.symbol === "cash");
    if (slab && spare > 0.5) list.push({ key: `${side}-cash`, trade: null, slab, width: spare });
    return list.sort((a, b) => a.slab.top - b.slab.top);
  };

  const sides = { sell: flows("sell"), buy: flows("buy") };
  const sums = { sell: sum(sides.sell), buy: sum(sides.buy) };
  const knot = Math.max(sums.sell, sums.buy);
  const streams = (["sell", "buy"] as const).flatMap((side) => {
    let at = (height - sums[side]) / 2;
    return sides[side].map(({ key, trade, slab, width }): Stream => {
      // The part that leaves is the foot of the slab; the part that arrives is its foot too.
      const edge = slab.top + Math.max(0, slab.height - width), near = at;
      at += width;
      const [from, to, x0, x1] = side === "sell" ? [edge, near, 0, 50] : [near, edge, 50, 100];
      return {
        key, trade, side,
        path: `M ${x0},${from} ${curve(from, to, x0, x1)} L ${x1},${to + width} ${curve(to + width, from + width, x1, x0)} Z`,
        middle: `M ${x0},${from + width / 2} ${curve(from + width / 2, to + width / 2, x0, x1)}`,
      };
    });
  });
  return { left, right, height, streams, short: scale.band < TWO_LINES, knot: { top: (height - knot) / 2, height: knot } };
}

const sum = (list: { width: number }[]) => list.reduce((n, f) => n + f.width, 0);
