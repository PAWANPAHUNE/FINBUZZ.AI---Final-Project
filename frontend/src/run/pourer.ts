// What flows in the run view. A drop leaves the Core when a saved turn begins, stays at its place
// while the turn is at work and comes back when it ended: as metal with figures, as an empty ring
// when no model saw them, not at all when nothing came. It only draws; what is true is in the scene.
import { flow, newPose, poseOf, pour, type CoreState } from "../metal/pose";
import type { Metal } from "../metal/smith";
import type { LayOut, Spot, Way } from "./layout";
import type { Trip } from "./scene";

type Leg = "wait" | "out" | "beyond" | "stay" | "home" | "back" | "sink";
interface Flight { trip: Trip; leg: Leg; p: number; wait: number; ended: boolean; way: Way; beyond: Way[] }

/** Seconds on the screen for each part of a way. */
const LONG: Record<Exclude<Leg, "wait">, number> = { out: 0.52, beyond: 0.44, stay: 0.16, home: 0.44, back: 0.56, sink: 0.4 };
const inOut = (k: number) => (k < 0.5 ? 4 * k * k * k : 1 - (-2 * k + 2) ** 3 / 2);
const STILL = 1.65;

export interface Shown {
  layout: LayOut;
  trips: readonly Trip[];
  done: ReadonlySet<string>;
  going: ReadonlySet<string>;
  core: CoreState;
  /** Helpers whose own model is thinking. */
  thinking: ReadonlySet<string>;
  /** At the end the Core lies flat and bright, so that a figure can stand on it. */
  plate: number;
  /** What is yours went to the model with its figures. */
  goldWent: boolean;
  still: boolean;
  quick: number;
}

export class Pourer {
  private readonly pose = newPose();
  private readonly wanted = newPose();
  private readonly helper = newPose();
  private flights = new Map<string, Flight>();
  private filled = new Map<string, number>();
  private size = new Map<string, number>();
  private plate = 0;
  private gulp = 0;
  private dull = 0;
  private begun = new Set<string>();
  private shown: Shown | null = null;
  /** Told when a drop reaches a place and when it leaves it: the page lights the name. */
  onLit: (place: string, lit: boolean) => void = () => {};

  /** A new moment. `jump`: go there at once, without the ways in between. */
  show(next: Shown, jump: boolean): void {
    this.shown = next;
    const now = (t: Trip) => next.done.has(t.turn) || next.going.has(t.turn);
    if (jump || next.still) {
      for (const f of this.flights.values()) this.light(f, false);
      this.flights.clear();
      this.begun = new Set(next.trips.filter((t) => next.done.has(t.turn)).map((t) => t.id));
      this.filled = new Map();
      for (const t of next.trips) if (next.done.has(t.turn) && t.brings !== "nothing") this.fill(t.to);
      if (next.still) return;
    }
    let row = 0;
    for (const t of next.trips) {
      const f = this.flights.get(t.id);
      if (f) f.ended = next.done.has(t.turn);
      else if (now(t) && !this.begun.has(t.id)) this.send(t, row++ * 0.09, next.done.has(t.turn));
    }
  }

  /** From the sources back to the Core once more: where this figure came from. */
  trace(turns: readonly string[]): void {
    if (!this.shown || this.shown.still) return;
    for (const t of this.shown.trips) {
      if (!turns.includes(t.turn) || t.brings === "nothing") continue;
      this.send(t, 0, true);
      const f = this.flights.get(t.id);
      if (f) { f.leg = f.beyond.length ? "home" : "back"; this.light(f, true); }
    }
  }

  private send(trip: Trip, wait: number, ended: boolean): void {
    const { layout } = this.shown!, way = layout.way(layout.seat(trip.from) ? trip.from : "core", trip.to);
    this.begun.add(trip.id);
    if (!way) return;
    const beyond = trip.behind.map((b) => layout.way(trip.to, b)).filter((b) => b !== undefined);
    this.flights.set(trip.id, { trip, leg: "wait", p: 0, wait, ended, way, beyond });
  }
  private fill(place: string): void { this.filled.set(place, (this.filled.get(place) ?? 0) + 1); }
  private light(f: Flight, lit: boolean): void { for (const p of [f.trip.to, ...f.trip.behind]) this.onLit(p, lit); }

  private step(f: Flight, dt: number): boolean {
    if (f.leg === "wait") { f.wait -= dt; if (f.wait <= 0) { f.leg = "out"; f.p = 0; } return true; }
    f.p += dt / LONG[f.leg];
    if (f.p < 1) return true;
    if (f.leg === "stay" && !f.ended) return true;
    const next = (leg: Leg) => { f.leg = leg; f.p = 0; return true; };
    switch (f.leg) {
      case "out": this.light(f, true); return next(f.beyond.length ? "beyond" : "stay");
      case "beyond": return next("stay");
      case "stay": return next(f.trip.brings === "nothing" ? "sink" : f.beyond.length ? "home" : "back");
      case "home": return next("back");
      case "back": this.gulp = Math.min(0.16, this.gulp + 0.08); if ((this.filled.get(f.trip.to) ?? 0) === 0) this.fill(f.trip.to); this.light(f, false); return false;
      default: this.light(f, false); return false;
    }
  }

  draw(metal: Metal, t: number, dt: number): boolean {
    const s = this.shown;
    if (!s) return false;
    const { core } = s.layout, still = s.still, near = (speed: number) => (still ? 1 : 1 - Math.exp(-dt * speed));
    metal.soft = [9, 5];
    this.dull += ((s.core === "refused" ? 1 : 0) - this.dull) * near(7);
    metal.dull = this.dull * 0.8;

    // the Core
    const going = [...this.flights.values()].filter((f) => f.leg !== "wait");
    const aim = going.find((f) => f.trip.from === "core" && f.leg === "out")?.way.at(0.6);
    poseOf(s.core, still ? STILL : t, this.wanted, aim ? Math.atan2(aim.y - core.y, aim.x - core.x) / (Math.PI * 2) : 0);
    const far = flow(this.pose, this.wanted, still ? 9 : dt, 8);
    this.plate += (s.plate - this.plate) * near(9);
    this.gulp *= still ? 0 : Math.exp(-dt * 5);
    const r = core.r * (1 + this.gulp);
    if (this.plate < 0.98) pour(metal, this.pose, core.x, core.y, r * (1 - 0.45 * this.plate));
    if (this.plate > 0.02) metal.add(core.x, core.y, r * (0.6 + 0.72 * this.plate), { h: r * (0.6 - 0.12 * this.plate), corner: r * 0.5, lift: this.plate });

    // the wells: what a tool gave stays with it
    let moves = false;
    for (const [id, spot] of s.layout.at) {
      const isMine = id.startsWith("yours:"), isTool = !id.startsWith("source:");
      const full = this.filled.get(id) ?? 0, wanted = isTool && full ? spot.r - 5 : 0, was = this.size.get(id) ?? 0;
      const now = was + (wanted - was) * near(8);
      this.size.set(id, now);
      if (Math.abs(wanted - now) > 0.2) moves = true;
      if (id.startsWith("agent:") && s.thinking.has(id)) {
        poseOf("thinks", still ? STILL : t, this.helper);
        pour(metal, this.helper, spot.x, spot.y, spot.r * 0.8);
        moves = true;
      } else if (now > 1) metal.add(spot.x, spot.y, now, { gold: isMine, lift: 1 });
    }

    // the drops on their way
    for (const f of [...this.flights.values()]) {
      if (!this.step(f, dt * s.quick)) { this.flights.delete(f.trip.id); continue; }
      if (f.leg !== "wait") this.drop(metal, f, t, core);
    }
    return !still && (far > 0.004 || this.flights.size > 0 || moves || this.gulp > 0.004 || Math.abs(s.plate - this.plate) > 0.01 || !["rests", "done", "refused"].includes(s.core));
  }

  private drop(metal: Metal, f: Flight, t: number, core: Spot): void {
    const k = inOut(Math.min(1, f.p)), gold = f.trip.to.startsWith("yours:") && this.shown!.goldWent;
    const line = (way: Way, at: number, r: number, back: boolean) => {
      const from = back ? 1 - at : at;
      if (back && f.trip.brings === "closed") { const p = way.at(from); if (!p.under) metal.add(p.x, p.y, r + 1, { hole: r * 0.52, gold }); return; }
      // a thread of metal: the head and two that follow
      for (let j = 0; j < 3; j++) {
        const here = back ? Math.min(1, from + j * 0.055) : Math.max(0, from - j * 0.055), p = way.at(here);
        if (!p.under) metal.add(p.x, p.y, r * (1 - j * 0.27), { gold: gold && back });
      }
    };
    const small = f.trip.brings === "words" ? 8 : 12;
    if (f.leg === "out") line(f.way, k, 9, false);
    else if (f.leg === "beyond") for (const w of f.beyond) line(w, k, 8, false);
    else if (f.leg === "stay") {
      const beat = 8 + 2.4 * Math.sin(t * 5);
      for (const w of f.beyond.length ? f.beyond : [f.way]) { const p = w.at(1); metal.add(p.x, p.y, beat); }
    } else if (f.leg === "home") for (const w of f.beyond) line(w, k, small - 1, true);
    else if (f.leg === "sink") { const p = f.way.at(1); metal.add(p.x, p.y, 9 * (1 - k)); }
    else {
      const p = f.way.at(1 - k);
      // Gold never flows into the silver: it ends at its rim.
      if (gold && Math.hypot(p.x - core.x, p.y - core.y) < core.r * 1.15) return;
      line(f.way, k, small, true);
    }
  }
}
