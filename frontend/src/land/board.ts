// Words over a land. They are SVG text, so they stay sharp and take their colours from the tokens.
// None covers another: whoever comes first has the place, so the weightiest word is put first.
import type { Size } from "./view";

export interface Text { el: SVGTextElement; wide: number; says: string }
interface Box { left: number; right: number; top: number; bottom: number }
export type Anchor = "start" | "middle" | "end";

const SVG = "http://www.w3.org/2000/svg";
export const LINE = 17;
const EDGE = 4, GAP = 3;

export class Board {
  private taken: Box[] = [];
  private size: Size = { width: 0, height: 0 };
  private readonly texts: Text[] = [];

  constructor(private readonly svg: SVGSVGElement) { svg.setAttribute("visibility", "hidden"); }

  make<K extends "text" | "path" | "circle">(kind: K, looks: string): SVGElementTagNameMap[K] {
    const el = document.createElementNS(SVG, kind);
    el.setAttribute("class", looks);
    this.svg.append(el);
    return el;
  }
  text(says: string, looks: string): Text {
    const made = { el: this.make("text", looks), wide: 0, says: "" };
    this.texts.push(made);
    this.say(made, says);
    return made;
  }
  say(text: Text, says: string): void {
    if (text.says === says) return;
    text.says = says;
    text.el.textContent = says;
    // What is not displayed has no width.
    show(text.el, true);
    text.wide = text.el.getComputedTextLength?.() || says.length * 7.5;
  }
  /** When the type has arrived. */
  measure(): void {
    for (const t of this.texts) {
      show(t.el, true);
      t.wide = t.el.getComputedTextLength?.() || t.wide;
    }
  }
  begin(size: Size): void {
    this.svg.removeAttribute("visibility");
    this.taken = [];
    this.size = size;
  }
  keep(box: Box): void { this.taken.push(box); }

  /** Puts words under one another, or none of them when there is no room. `y` is the first line. */
  put(lines: Text[], x: number, y: number, anchor: Anchor = "middle"): boolean {
    const wide = Math.max(...lines.map((t) => t.wide)), left = anchor === "start" ? x : anchor === "end" ? x - wide : x - wide / 2;
    const box = { left: left - GAP, right: left + wide + GAP, top: y - LINE + 3, bottom: y + (lines.length - 1) * LINE + 5 };
    const on = box.left >= -EDGE && box.right <= this.size.width + EDGE && box.top >= -EDGE && box.bottom <= this.size.height + EDGE && !this.taken.some((b) => meet(b, box));
    lines.forEach((t, n) => {
      show(t.el, on);
      if (!on) return;
      t.el.setAttribute("x", r(x)); t.el.setAttribute("y", r(y + n * LINE));
      t.el.setAttribute("text-anchor", anchor);
    });
    if (on) this.taken.push(box);
    return on;
  }
  /** A flag on a stem over a point. It always finds a place: it moves up, and in from the edge. */
  pin(lines: Text[], stem: SVGPathElement, dot: SVGCircleElement, at: { x: number; y: number }, high = 30): void {
    const wide = Math.max(...lines.map((t) => t.wide)), tall = lines.length * LINE;
    const x = Math.min(this.size.width - wide / 2 - EDGE, Math.max(wide / 2 + EDGE, at.x));
    let y = Math.max(tall + EDGE, at.y - high);
    const box = (): Box => ({ left: x - wide / 2 - GAP * 2, right: x + wide / 2 + GAP * 2, top: y - tall - 2, bottom: y + 3 });
    for (let k = 0; k < 8 && this.taken.some((t) => meet(t, box())); k++) y = Math.max(tall + EDGE, y - LINE);
    this.taken.push(box(), { left: at.x - 6, right: at.x + 6, top: at.y - 6, bottom: at.y + 6 });
    for (const el of [stem, dot]) show(el, true);
    lines.forEach((t, n) => {
      show(t.el, true);
      t.el.setAttribute("x", r(x)); t.el.setAttribute("y", r(y - 4 - (lines.length - 1 - n) * LINE));
      t.el.setAttribute("text-anchor", "middle");
    });
    dot.setAttribute("cx", r(at.x)); dot.setAttribute("cy", r(at.y));
    stem.setAttribute("d", `M${r(at.x)} ${r(at.y - 5)}L${r(Math.min(x + wide / 2, Math.max(x - wide / 2, at.x)))} ${r(y + 1)}`);
  }
  end(): void { this.svg.replaceChildren(); }
}

export const r = (v: number) => v.toFixed(1);
const meet = (a: Box, b: Box) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
export const show = (el: SVGElement, on: boolean) => (on ? el.removeAttribute("display") : el.setAttribute("display", "none"));
