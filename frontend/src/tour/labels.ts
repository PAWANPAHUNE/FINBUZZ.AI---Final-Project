// The words on the relief: names along the edges, the scale, and the pins. They are SVG text over the
// picture, so they stay sharp, take their colours from the tokens and never cover one another.
import type { Vector3 } from "three";
import type { Land, Place } from "./field";
import type { Words } from "./scene";

export interface Seen {
  world: (u: number, value: number, v: number) => Vector3;
  /** Where the top of a place is now: the one under the pointer is raised a little. */
  topOf: (at: Place) => Vector3;
  onScreen: (p: Vector3) => { x: number; y: number };
  turn: number;
  tilt: number;
  floor: number;
  width: number;
  height: number;
  marks: Place[];
  isHidden: (at: Place) => boolean;
}

interface Text { el: SVGTextElement; wide: number }
interface Box { left: number; right: number; top: number; bottom: number }

const SVG = "http://www.w3.org/2000/svg";
const LINE = 16, OUT = 0.42, STEM = 30, PAD = 5, MOST_PINS = 2;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** All are Nifty indices, and the page says so. */
export const short = (name: string) => name.replace(/^Nifty /, "");

export class Labels {
  private readonly sectors: Text[];
  private readonly months: (Text & { week: number })[];
  private readonly levels: (Text & { value: number; tick: SVGPathElement })[];
  private readonly pins: { head: Text; under: Text; stem: SVGPathElement; dot: SVGCircleElement; said: string }[];

  constructor(private readonly svg: SVGSVGElement, private readonly land: Land, private readonly words: Words) {
    this.sectors = words.sectors.map((name) => this.text(short(name), "edge"));
    const first = words.weeks.map((day, week) => ({ week, month: day.slice(5, 7) })).filter(({ month }, n, all) => n > 0 && all[n - 1]!.month !== month);
    this.months = first.map(({ week, month }) => ({ week, ...this.text(MONTHS[Number(month) - 1]!, "edge") }));
    // Not every line needs its figure: at most seven, and always that of the Nifty 50.
    const every = land.step * Math.ceil(land.levels.length / 7);
    this.levels = land.levels.filter((v) => Math.abs(v / every - Math.round(v / every)) < 1e-6)
      .map((value) => ({ value, tick: this.make("path", "notch"), ...this.text(words.level(value), value === 0 ? "level zero" : "level") }));
    this.pins = Array.from({ length: MOST_PINS }, () => ({ stem: this.make("path", "stem"), dot: this.make("circle", "dot"), head: this.text("", "pin"), under: this.text("", "pin under"), said: "" }));
    for (const { dot } of this.pins) dot.setAttribute("r", "4.5");
    // They have no place before the first picture.
    svg.setAttribute("visibility", "hidden");
  }

  private make<K extends "text" | "path" | "circle">(kind: K, looks: string): SVGElementTagNameMap[K] {
    const el = document.createElementNS(SVG, kind);
    el.setAttribute("class", looks);
    this.svg.append(el);
    return el;
  }
  private text(says: string, looks: string): Text {
    const el = this.make("text", looks);
    el.textContent = says;
    return { el, wide: el.getComputedTextLength?.() ?? says.length * 7 };
  }
  measure(): void {
    for (const t of [...this.sectors, ...this.months, ...this.levels]) {
      // What is not displayed has no width.
      show(t.el, true);
      t.wide = t.el.getComputedTextLength();
    }
    for (const p of this.pins) p.said = "";
  }
  end(): void { this.svg.replaceChildren(); }

  place(seen: Seen): void {
    const { land } = this, taken: Box[] = [];
    this.svg.removeAttribute("visibility");
    const lastU = land.sectors - 1, lastV = land.weeks - 1, a = (seen.turn * Math.PI) / 180;
    const base = (u: number, v: number, du = 0, dv = 0) => {
      const p = seen.world(u, seen.floor, v);
      p.x += du; p.z += dv;
      return seen.onScreen(p);
    };
    this.pin(seen, taken);
    // The scale stands at the corner that lies furthest to the left.
    const corners = [[0, 0], [lastU, 0], [lastU, lastV], [0, lastV]] as const;
    const [cu, cv] = corners.reduce((best, c) => (base(c[0], c[1]).x < base(best[0], best[1]).x ? c : best));
    const flat = seen.tilt > 74;
    const known = land.at(cu, cv);
    for (const l of this.levels) {
      const p = seen.onScreen(seen.world(cu, l.value, cv));
      const on = !flat && this.put(l, p.x - 12, p.y + 4.5, "end", seen, taken);
      show(l.el, on);
      show(l.tick, on);
      if (on) l.tick.setAttribute("d", `M${r(p.x - 8)} ${r(p.y)}H${r(p.x - (l.value > known ? 0 : 1))}`);
    }
    // Names stand along the edges that face whoever looks.
    const front = Math.cos(a) >= 0 ? lastV : 0, side = Math.sin(a) >= 0 ? lastU : 0;
    const outV = front ? OUT : -OUT, outU = side ? OUT : -OUT;
    const along = (t: Text, u: number, v: number, du: number, dv: number) => {
      const at = base(u, v, du, dv), edge = base(u, v), dx = at.x - edge.x, dy = at.y - edge.y, far = Math.hypot(dx, dy) || 1;
      const lean = dx / far;
      return this.put(t, at.x, at.y + 4 + (dy / far) * 6, lean > 0.38 ? "start" : lean < -0.38 ? "end" : "middle", seen, taken);
    };
    const order = [0, lastU, ...this.sectors.map((_, n) => n).slice(1, -1)];
    for (const n of order) along(this.sectors[n]!, n, front, 0, outV);
    for (const m of this.months) along(m, side, m.week, outU, 0);
  }

  private pin(seen: Seen, taken: Box[]): void {
    this.pins.forEach((pin, n) => {
      const at = seen.marks[n], parts = [pin.stem, pin.dot, pin.head.el, pin.under.el];
      if (!at || Number.isNaN(this.land.at(at.sector, at.week))) return parts.forEach((p) => show(p, false));
      const says = this.words.say(at), key = `${says.head} ${says.under}`;
      if (key !== pin.said) {
        pin.said = key;
        pin.head.el.textContent = says.head;
        pin.under.el.textContent = says.under;
        // What is not displayed has no width.
        show(pin.head.el, true); show(pin.under.el, true);
        pin.head.wide = pin.head.el.getComputedTextLength?.() ?? says.head.length * 8;
        pin.under.wide = pin.under.el.getComputedTextLength?.() ?? says.under.length * 7;
      }
      const p = seen.onScreen(seen.topOf(at));
      const wide = Math.max(pin.head.wide, pin.under.wide), x = Math.min(seen.width - wide / 2 - PAD, Math.max(wide / 2 + PAD, p.x));
      let y = Math.max(LINE * 2 + PAD, p.y - STEM);
      const box = (): Box => ({ left: x - wide / 2 - PAD, right: x + wide / 2 + PAD, top: y - LINE * 2 - 2, bottom: y + 3 });
      for (let k = 0; k < 8 && taken.some((t) => meet(t, box())); k++) y = Math.max(LINE * 2 + PAD, y - LINE);
      taken.push(box(), { left: p.x - 5, right: p.x + 5, top: p.y - 5, bottom: p.y + 5 });
      parts.forEach((q) => show(q, true));
      pin.dot.setAttribute("cx", r(p.x)); pin.dot.setAttribute("cy", r(p.y));
      // A place behind a hill says so: its ring is open.
      pin.dot.classList.toggle("behind", seen.isHidden(at));
      pin.stem.setAttribute("d", `M${r(p.x)} ${r(p.y - 5)}L${r(Math.min(x + wide / 2, Math.max(x - wide / 2, p.x)))} ${r(y + 2)}`);
      for (const [t, up] of [[pin.head, LINE + 1], [pin.under, 1]] as const) { t.el.setAttribute("x", r(x)); t.el.setAttribute("y", r(y - up - 2)); }
    });
  }

  /** Puts a word where nothing stands yet, or leaves it away: a finger or the keys still read it. */
  private put(t: Text, x: number, y: number, anchor: "start" | "middle" | "end", seen: Seen, taken: Box[]): boolean {
    const left = anchor === "start" ? x : anchor === "end" ? x - t.wide : x - t.wide / 2;
    const box = { left: left - 3, right: left + t.wide + 3, top: y - LINE + 2, bottom: y + 5 };
    const on = left >= 0 && box.right <= seen.width + 3 && box.top >= 0 && box.bottom <= seen.height && !taken.some((b) => meet(b, box));
    show(t.el, on);
    if (!on) return false;
    taken.push(box);
    t.el.setAttribute("x", r(x)); t.el.setAttribute("y", r(y));
    t.el.setAttribute("text-anchor", anchor);
    return true;
  }
}

const r = (v: number) => v.toFixed(1);
const meet = (a: Box, b: Box) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
const show = (el: SVGElement, on: boolean) => (on ? el.removeAttribute("display") : el.setAttribute("display", "none"));
