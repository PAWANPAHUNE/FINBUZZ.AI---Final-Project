// One smith makes all the metal of the app. A single WebGL context draws every drop, and each piece
// on a page shows its own copy, so a button scrolls with its page and there is never a second
// context. Quicksilver is what the agents do, gold is what is yours: the two are drawn apart and
// never flow together.
import { wantsStill } from "../land/view";
import { FRAGMENT, MOST, VERTEX } from "./metal.glsl";

export interface Shape {
  /** Half height. Round without it. */
  h?: number;
  corner?: number;
  /** A round hole of this radius in the middle. */
  hole?: number;
  gold?: boolean;
  /** 0: a round drop. 1: pressed flat, with a calm bright top on which dark words can stand. */
  lift?: number;
}

/** What a piece is drawn with. All in pixels of the page, from the corner of its canvas. */
export class Metal {
  readonly at = new Float32Array(MOST * 4);
  readonly of = new Float32Array(MOST * 4);
  many = 0;
  /** How far two drops reach for each other: silver, gold. */
  soft: [number, number] = [9, 5];
  /** 0 bright, 1 tarnished: what was refused. */
  dull = 0;
  shadow = 1;
  width = 0;
  height = 0;

  add(x: number, y: number, w: number, { h = w, corner = Math.min(w, h), hole = 0, gold = false, lift = 0 }: Shape = {}): void {
    if (this.many >= MOST || w <= 0.2 || h <= 0.2) return;
    this.at.set([x, y, w, h], this.many * 4);
    this.of.set([corner, hole, gold ? 1 : 0, lift], this.many * 4);
    this.many++;
  }
}

/** Draws one picture. `t`: seconds since it was made. Says true while it must move at full speed. */
export type Draw = (metal: Metal, t: number, dt: number) => boolean | void;

export interface Piece {
  /** Something changed: draw at full speed for a moment. */
  wake: (ms?: number) => void;
  stop: () => void;
}

interface Held {
  canvas: HTMLCanvasElement;
  paper: CanvasRenderingContext2D;
  draw: Draw;
  born: number;
  last: number;
  until: number;
  seen: boolean;
  busy: boolean;
}

const HALF_LIFE = 0.12;
/** A drop at rest only takes the light that glides over it: every third picture is enough. */
const REST_EVERY = 3;

class Smith {
  private readonly gl: WebGL2RenderingContext;
  private readonly at: Record<string, WebGLUniformLocation | null> = {};
  private readonly held = new Set<Held>();
  private readonly metal = new Metal();
  private readonly eye: IntersectionObserver;
  private frame = 0;
  private count = 0;
  private before = 0;
  private hand = { x: 0, y: 0, atX: 0, atY: 0 };
  private lost = false;
  mood = 0;

  constructor(private readonly bench: HTMLCanvasElement) {
    this.gl = bench.getContext("webgl2", { alpha: true, premultipliedAlpha: true, antialias: false, powerPreference: "high-performance" })!;
    this.tools();
    bench.addEventListener("webglcontextlost", (e) => { e.preventDefault(); this.lost = true; });
    bench.addEventListener("webglcontextrestored", () => { this.lost = false; this.tools(); this.all(); });
    this.eye = new IntersectionObserver((seen) => {
      for (const one of seen) for (const piece of this.held) if (piece.canvas === one.target) piece.seen = one.isIntersecting;
      this.go();
    }, { rootMargin: "60px" });
    // The light follows the hand a little, on every piece at once: it is one room.
    addEventListener("pointermove", (e) => {
      this.hand.atX = e.clientX / innerWidth - 0.5;
      this.hand.atY = e.clientY / innerHeight - 0.5;
    }, { passive: true });
    addEventListener("resize", () => this.all());
    document.addEventListener("visibilitychange", () => this.go());
  }

  private tools(): void {
    const gl = this.gl, program = gl.createProgram()!;
    for (const [kind, text] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]] as const) {
      const shader = gl.createShader(kind)!;
      gl.shaderSource(shader, text);
      gl.compileShader(shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS) && !gl.isContextLost()) throw new Error(gl.getShaderInfoLog(shader) ?? "The metal could not be made");
      gl.attachShader(program, shader);
    }
    gl.linkProgram(program);
    gl.useProgram(program);
    for (const name of ["size", "origin", "screen", "scale", "time", "light", "mood", "dull", "shadow", "many", "at", "of", "soft"]) this.at[name] = gl.getUniformLocation(program, name);
  }

  take(canvas: HTMLCanvasElement, draw: Draw): Piece {
    const now = performance.now();
    const piece: Held = { canvas, paper: canvas.getContext("2d")!, draw, born: now, last: now, until: now + 900, seen: true, busy: true };
    this.held.add(piece);
    this.eye.observe(canvas);
    this.go();
    return {
      wake: (ms = 700) => { piece.until = Math.max(piece.until, performance.now() + ms); this.go(); },
      stop: () => { this.held.delete(piece); this.eye.unobserve(canvas); },
    };
  }

  /** The next picture of everything, also what lies still. */
  all(): void {
    const now = performance.now();
    for (const piece of this.held) piece.until = Math.max(piece.until, now + 60);
    this.go();
  }

  private go(): void {
    if (!this.frame && this.held.size && !document.hidden) this.frame = requestAnimationFrame(this.step);
  }

  private readonly step = (now: number): void => {
    this.frame = 0;
    if (document.hidden || this.lost) return;
    const dt = Math.min(0.05, (now - (this.before || now)) / 1000), still = wantsStill();
    this.before = now;
    this.count++;
    const near = 1 - Math.pow(0.5, dt / HALF_LIFE);
    this.hand.x += (this.hand.atX - this.hand.x) * near;
    this.hand.y += (this.hand.atY - this.hand.y) * near;
    const due = [...this.held].filter((p) => p.seen && (p.busy || now < p.until || (!still && this.count % REST_EVERY === 0)));
    // All places are read before anything is drawn, so that the page is measured once.
    const places = due.map((p) => p.canvas.getBoundingClientRect());
    due.forEach((piece, n) => this.make(piece, places[n]!, now, still));
    if (!still || due.length) this.go();
  };

  private make(piece: Held, place: DOMRect, now: number, still: boolean): void {
    const { gl, metal, at, bench } = this, { canvas } = piece;
    const width = canvas.clientWidth, height = canvas.clientHeight;
    if (!width || !height) return;
    const scale = Math.min(devicePixelRatio || 1, 2), w = Math.round(width * scale), h = Math.round(height * scale);
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    if (bench.width < w || bench.height < h) { bench.width = Math.max(bench.width, w); bench.height = Math.max(bench.height, h); }
    metal.many = 0;
    metal.dull = 0;
    metal.shadow = 1;
    metal.soft = [9, 5];
    metal.width = width;
    metal.height = height;
    const t = (now - piece.born) / 1000;
    const busy = piece.draw(metal, t, Math.min(0.05, (now - piece.last) / 1000)) === true;
    piece.last = now;
    // Who wants no movement gets the last picture of it.
    piece.busy = busy;
    gl.viewport(0, 0, w, h);
    gl.uniform2f(at.size!, width, height);
    gl.uniform2f(at.origin!, place.left, place.top);
    gl.uniform2f(at.screen!, innerWidth, innerHeight);
    gl.uniform1f(at.scale!, scale);
    gl.uniform1f(at.time!, still ? 0 : now / 1000);
    gl.uniform3f(at.light!, still ? 0.9 : now / 3400, still ? 0 : this.hand.x, still ? 0 : this.hand.y);
    gl.uniform1f(at.mood!, this.mood);
    gl.uniform1f(at.dull!, metal.dull);
    gl.uniform1f(at.shadow!, metal.shadow);
    gl.uniform1i(at.many!, metal.many);
    gl.uniform4fv(at.at!, metal.at);
    gl.uniform4fv(at.of!, metal.of);
    gl.uniform2f(at.soft!, metal.soft[0], metal.soft[1]);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    piece.paper.clearRect(0, 0, w, h);
    piece.paper.drawImage(bench, 0, bench.height - h, w, h, 0, 0, w, h);
  }
}

let smith: Smith | null | undefined;
function theSmith(): Smith | null {
  if (smith !== undefined) return smith;
  try {
    const bench = document.createElement("canvas");
    smith = typeof WebGL2RenderingContext !== "undefined" && bench.getContext("webgl2") ? new Smith(bench) : null;
  } catch {
    smith = null;
  }
  return smith;
}

/** Draws metal on a canvas from now on. Null where a browser cannot: the stylesheet has a plain look for it. */
export const forge = (canvas: HTMLCanvasElement, draw: Draw): Piece | null => theSmith()?.take(canvas, draw) ?? null;

/** -1 a falling day, 0, 1 a rising one: cooler or warmer light on all metal. */
export function lightMetal(mood: number): void {
  const one = theSmith();
  if (!one) return;
  one.mood = mood;
  one.all();
}
