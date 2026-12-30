// The plots in three dimensions. Loaded only when a portfolio is shown.
import { BufferAttribute, BufferGeometry, Color, DoubleSide, DynamicDrawUsage, Mesh, ShaderMaterial, Sphere, Vector3 } from "three";
import { Board, LINE, r, show, type Text } from "../land/board";
import { depthOf, isDark, lightOf, LINES, stageOf, type Heard } from "../land/stage";
import { DEEP, settle, WIDE, type Room, type Seen, type Size } from "../land/view";
import { allowed, cornersOf, heightsOf, laid, type Fence, type Heights, type Plot, type Rect, type Row } from "./ground";

export interface Words {
  name: (n: number) => string;
  /** The gain as text, and the part of the money. */
  gain: (n: number) => string;
  share: (n: number) => string;
  level: (value: number) => string;
  /** What stands on the flag of a plot. */
  flag: (n: number) => [string, string];
}

export interface View {
  turn: (degrees: number) => void;
  tilt: (degrees: number) => void;
  look: (from: "side" | "above") => void;
  mark: (places: number[]) => void;
  /** The ground moves to these figures. */
  go: (plots: Plot[], fence: Fence | null) => void;
  end: () => void;
}

export const SIDE: Seen = { turn: -33, tilt: 40 }, ABOVE: Seen = { turn: 0, tilt: 89.5 };
export const roomOf = ({ width }: Size): Room => (width < 560 ? { left: 104, right: 8, top: 40, under: 10 } : { left: 118, right: 30, top: 44, under: 18 });

const GAP = 0.05, LIFT = 0.16, LIFT_MS = 90, GO_MS = 620, RISE_MS = 620, AFTER_MS = 90;
/** Six faces, that on top in two parts, each of two triangles. */
const FACES = 6, PER_PLOT = FACES * 4;
const FENCE_HIGH = 0.5, POST = 0.035, RAIL = 0.022, POST_EVERY = 0.42;
const MOST_FLAGS = 2, LIES_FROM = 66, LIES_AT = 88;

export function mount(box: HTMLElement, canvas: HTMLCanvasElement, svg: SVGSVGElement, first: Plot[], rows: Row[], fence: Fence | null, words: Words, heard: Heard<number>, build = false): View {
  const count = first.length;
  // What stands now, and from where to where it goes.
  let from = first.map((p) => ({ share: p.share, gain: p.gain ?? 0 })), to = from, now = from, gone = 1, limit = fence;
  let rects: Rect[] = [], heights: Heights = heightsOf(now.map((p) => p.gain));
  const lifts = first.map(() => 0), wants = first.map(() => 0);
  let age = build ? 0 : Infinity, marks: number[] = [], form = 0;

  const uniforms = {
    every: { value: 1 }, light: { value: new Vector3() }, dark: { value: 0 }, depth: { value: 1 }, stands: { value: 1 }, most: { value: 1 },
    gain1: { value: new Color() }, gain2: { value: new Color() }, loss1: { value: new Color() }, loss2: { value: new Color() }, level: { value: new Color() },
    ink: { value: new Color() }, line: { value: new Color() }, side: { value: new Color() }, over: { value: new Color() },
  };
  const material = new ShaderMaterial({ uniforms, vertexShader: VERTEX, fragmentShader: GROUND, side: DoubleSide });
  const made = {
    position: new Float32Array(count * PER_PLOT * 3), facing: new Float32Array(count * PER_PLOT * 3), about: new Float32Array(count * PER_PLOT * 4),
  };
  const ground = new BufferGeometry();
  const held = Object.entries(made).map(([name, values]) => { const a = new BufferAttribute(values, name === "about" ? 4 : 3); a.setUsage(DynamicDrawUsage); ground.setAttribute(name, a); return a; });
  ground.setIndex(Array.from({ length: count * FACES }, (_, f) => [0, 1, 2, 0, 2, 3].map((k) => f * 4 + k)).flat());
  ground.boundingSphere = new Sphere(new Vector3(), WIDE + DEEP);
  const wood = new ShaderMaterial({ uniforms: { colour: { value: new Color() }, light: uniforms.light, dark: uniforms.dark }, vertexShader: PLAIN, fragmentShader: WOOD });
  const posts = new Mesh(new BufferGeometry(), wood);
  posts.frustumCulled = false;

  const grown = (n: number) => settle((age - n * AFTER_MS) / RISE_MS);
  const isLevel = (n: number) => first[n]!.gain === null || first[n]!.key === "Cash";
  /** From straight above the land lies down: then it is an exact plan, and no height hides a neighbour. */
  let stands = 1;
  const topOf = (n: number) => (now[n]!.gain * grown(n) * stands - heights.middle) * heights.scale + lifts[n]! * stands;

  /** Writes the plots as they stand now into the memory of the graphics chip. */
  const shape = () => {
    rects = laid(now.map((p) => p.share), rows);
    const low = (heights.floor - heights.middle) * heights.scale;
    let v = 0;
    uniforms.stands.value = stands;
    const corner = (x: number, y: number, z: number, nx: number, ny: number, nz: number, value: number, top: number, over: number, level: number) => {
      made.position.set([x, y, z], v * 3);
      made.facing.set([nx, ny, nz], v * 3);
      made.about.set([value, top, over, level], v * 4);
      v++;
    };
    rects.forEach((rect, n) => {
      // What is not owned has no ground: its corners lie in one point.
      if (rect.wide * rect.deep < 1e-4) { for (let k = 0; k < PER_PLOT; k++) corner(rect.x, low, rect.z, 0, 1, 0, 0, 1, 0, 1); return; }
      // A plot too thin for its gap is drawn without one.
      const gx = Math.min(GAP, rect.wide / 4), gz = Math.min(GAP, rect.deep / 4), a = rect.x + gx, b = rect.x + rect.wide - gx, c = rect.z + gz, d = rect.z + rect.deep - gz;
      const y = topOf(n), gain = now[n]!.gain * grown(n), even = isLevel(n) ? 1 : 0, floor = heights.floor;
      const cut = allowed(rect, now[n]!.share, limit), mx = cut?.acrossX ? rect.x + rect.wide * cut.part : b, mz = cut && !cut.acrossX ? rect.z + rect.deep * cut.part : d;
      const top = (x1: number, x2: number, z1: number, z2: number, over: number) => {
        corner(x1, y, z1, 0, 1, 0, gain, 1, over, even); corner(x1, y, z2, 0, 1, 0, gain, 1, over, even); corner(x2, y, z2, 0, 1, 0, gain, 1, over, even); corner(x2, y, z1, 0, 1, 0, gain, 1, over, even);
      };
      const side = (x1: number, z1: number, x2: number, z2: number, nx: number, nz: number) => {
        corner(x1, y, z1, nx, 0, nz, gain, 0, 0, even); corner(x1, low, z1, nx, 0, nz, floor, 0, 0, even); corner(x2, low, z2, nx, 0, nz, floor, 0, 0, even); corner(x2, y, z2, nx, 0, nz, gain, 0, 0, even);
      };
      top(a, Math.min(mx, b), c, Math.min(mz, d), 0);
      if (cut?.acrossX) top(mx, b, c, d, 1); else if (cut) top(a, b, mz, d, 1); else top(b, b, d, d, 0);
      side(a, d, b, d, 0, 1); side(b, d, b, c, 1, 0); side(b, c, a, c, 0, -1); side(a, c, a, d, -1, 0);
    });
    for (const a of held) a.needsUpdate = true;
    // The fences: posts and two rails, across each plot that is over the limit.
    const at: number[] = [], facing: number[] = [];
    rects.forEach((rect, n) => {
      const cut = allowed(rect, now[n]!.share, limit), y = topOf(n), high = FENCE_HIGH * Math.min(1, grown(n)) * Math.max(0.1, stands);
      if (!cut || high < 0.01) return;
      const long = cut.acrossX ? rect.deep : rect.wide, fixed = cut.acrossX ? rect.x + rect.wide * cut.part : rect.z + rect.deep * cut.part, start = (cut.acrossX ? rect.z : rect.x) + GAP, end = start + long - 2 * GAP;
      const wood = (a: number, b: number, low: number, up: number, thick: number) => (cut.acrossX ? block(at, facing, fixed - thick, fixed + thick, low, up, a, b) : block(at, facing, a, b, low, up, fixed - thick, fixed + thick));
      const many = Math.max(2, Math.round((end - start) / POST_EVERY));
      for (let k = 0; k <= many; k++) { const p = start + POST + ((end - start - 2 * POST) * k) / many; wood(p - POST, p + POST, y, y + high, POST); }
      for (const part of [0.42, 0.82]) wood(start, end, y + high * part - RAIL, y + high * part + RAIL, RAIL);
    });
    const next = new BufferGeometry();
    next.setAttribute("position", new BufferAttribute(new Float32Array(at), 3));
    next.setAttribute("facing", new BufferAttribute(new Float32Array(facing), 3));
    posts.geometry.dispose();
    posts.geometry = next;
    posts.visible = at.length > 0;
    form++;
  };
  /** The scale holds what stands and what is coming, so that no line jumps on the way. */
  const scaled = () => {
    heights = heightsOf([...from, ...to].map((p) => p.gain));
    uniforms.every.value = heights.step;
    uniforms.most.value = Math.max(1, Math.ceil(Math.max(heights.high, -heights.low) / heights.step));
  };
  scaled();
  shape();

  const board = new Board(svg);
  const zero = heights.levels.map((value) => ({ value, tick: board.make("path", "notch"), text: board.text(words.level(value), value === 0 ? "level zero" : "level") }));
  let levels = zero;
  const relevel = () => {
    for (const l of levels) { l.tick.remove(); l.text.el.remove(); }
    levels = heights.levels.map((value) => ({ value, tick: board.make("path", "notch"), text: board.text(words.level(value), value === 0 ? "level zero" : "level") }));
  };
  const names = first.map((_, n) => ({ name: board.text(words.name(n), "name"), more: board.text(words.gain(n), "more") }));
  const flags = Array.from({ length: MOST_FLAGS }, () => ({ stem: board.make("path", "stem"), dot: board.make("circle", "dot"), lines: [board.text("", "pin"), board.text("", "pin under")] as [Text, Text] }));
  for (const f of flags) f.dot.setAttribute("r", "4.5");

  const stage = stageOf<number>(box, canvas, svg, SIDE, (s) => {
    const hit = (from: Vector3, to: Vector3): number | null => {
      const way = to.clone().sub(from), low = (heights.floor - heights.middle) * heights.scale;
      let best: number | null = null, near = Infinity;
      rects.forEach((q, n) => {
        let a = 0, b = Infinity;
        for (const [o, d, min, max] of [[from.x, way.x, q.x, q.x + q.wide], [from.y, way.y, low, topOf(n)], [from.z, way.z, q.z, q.z + q.deep]] as const) {
          if (Math.abs(d) < 1e-9) { if (o < min || o > max) b = -1; continue; }
          const [t1, t2] = [(min - o) / d, (max - o) / d];
          a = Math.max(a, Math.min(t1, t2)); b = Math.min(b, Math.max(t1, t2));
        }
        if (a <= b && a < near) { near = a; best = n; }
      });
      return best;
    };
    const middleOf = (n: number, part = 0.5) => { const q = rects[n]!; return new Vector3(q.x + q.wide / 2, topOf(n), q.z + q.deep * part); };
    return {
      things: [new Mesh(ground, material), posts],
      points: () => cornersOf(rects, to.map((p) => p.gain), heights),
      // It is fitted to where it goes, not anew for each picture on the way.
      form: () => `${gone < 1 ? "goes" : "stands"} ${heights.low} ${heights.high}`,
      room: roomOf,
      move: (ms) => {
        let moves = false;
        if (gone < 1) {
          gone = Math.min(1, gone + ms / GO_MS);
          const t = settle(gone);
          now = to.map((p, n) => ({ share: from[n]!.share + (p.share - from[n]!.share) * t, gain: from[n]!.gain + (p.gain - from[n]!.gain) * t }));
          moves = true;
          if (gone === 1) { now = from = to; scaled(); relevel(); }
        }
        if (age < RISE_MS + count * AFTER_MS) { age += ms; moves = true; } else age = Infinity;
        const part = 1 - Math.exp(-ms / LIFT_MS);
        lifts.forEach((l, n) => {
          const left = wants[n]! - l;
          lifts[n] = Math.abs(left) < 0.002 ? wants[n]! : l + left * part;
          moves ||= l !== wants[n];
        });
        if (moves) shape();
        return moves;
      },
      looked: (camera, seen) => {
        lightOf(camera, uniforms.light.value);
        uniforms.depth.value = depthOf(seen);
        const next = 1 - Math.min(1, Math.max(0, (seen.tilt - LIES_FROM) / (LIES_AT - LIES_FROM)));
        if (next !== stands) { stands = next; shape(); }
      },
      words: (size, seen) => {
        board.begin(size);
        const isAbove = seen.tilt > 74, rises = age < Infinity;
        flags.forEach((f, k) => {
          const n = rises ? undefined : marks[k];
          if (n === undefined || !rects[n]) return [f.stem, f.dot, ...f.lines.map((l) => l.el)].forEach((el) => show(el, false));
          words.flag(n).forEach((says, i) => board.say(f.lines[i]!, says));
          board.pin(f.lines, f.stem, f.dot, s.onScreen(middleOf(n)));
        });
        // No word stands on a fence.
        rects.forEach((q, n) => {
          const cut = allowed(q, now[n]!.share, limit);
          if (!cut || isAbove) return;
          for (let k = 0; k <= 8; k++) {
            const p = s.onScreen(cut.acrossX ? new Vector3(q.x + q.wide * cut.part, topOf(n), q.z + (q.deep * k) / 8) : new Vector3(q.x + (q.wide * k) / 8, topOf(n), q.z + q.deep * cut.part));
            board.keep({ left: p.x - 9, right: p.x + 9, top: p.y - 24, bottom: p.y });
          }
        });
        // The scale stands at the corner that lies furthest to the left.
        const y = (value: number) => (value - heights.middle) * heights.scale;
        const corners = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([x, z]) => [(x! * WIDE) / 2, (z! * DEEP) / 2] as const);
        const left = corners.reduce((best, c) => (s.onScreen(new Vector3(c[0], 0, c[1])).x < s.onScreen(new Vector3(best[0], 0, best[1])).x ? c : best));
        for (const l of [...levels].sort((a, b) => Math.abs(a.value) - Math.abs(b.value))) {
          const p = s.onScreen(new Vector3(left[0], y(l.value), left[1]));
          const on = !isAbove && gone === 1 && board.put([l.text], p.x - 12, p.y + 4.5, "end");
          if (!on) show(l.text.el, false);
          show(l.tick, on);
          if (on) l.tick.setAttribute("d", `M${r(p.x - 8)} ${r(p.y)}H${r(p.x - 1)}`);
        }
        rects.forEach((q, n) => {
          const { name, more } = names[n]!, off = () => [name, more].forEach((t) => show(t.el, false));
          if (marks.includes(n) && !rises) return off();
          const at = (x: number, z: number) => s.onScreen(new Vector3(x, topOf(n), z)), mid = s.onScreen(middleOf(n));
          const [w, e, b, f] = [at(q.x, q.z + q.deep / 2), at(q.x + q.wide, q.z + q.deep / 2), at(q.x + q.wide / 2, q.z), at(q.x + q.wide / 2, q.z + q.deep)];
          // The room that a line of type has on a leaning plot: so wide at its middle, so high.
          const wide = Math.max(Math.abs(e.x - w.x), Math.abs(f.x - b.x)) * 0.94, high = Math.abs(e.y - w.y) + Math.abs(f.y - b.y);
          const inSight = hit(s.eye().clone(), middleOf(n).setY(topOf(n) + 0.02)) === n || isAbove;
          board.say(more, isAbove ? words.share(n) : words.gain(n));
          if (!inSight || q.wide * q.deep < 0.4) return off();
          if (wide > Math.max(name.wide, more.wide) && high > LINE * 2.4 && board.put([name, more], mid.x, mid.y - 2)) return;
          show(more.el, false);
          if (!(wide > name.wide && high > LINE * 1.2 && board.put([name], mid.x, mid.y + 5))) off();
        });
      },
      measure: () => board.measure(),
      paint: (put) => {
        put(uniforms.gain1.value, "--chart-heat-gain-1"); put(uniforms.gain2.value, "--chart-heat-gain-2");
        put(uniforms.loss1.value, "--chart-heat-loss-1"); put(uniforms.loss2.value, "--chart-heat-loss-2"); put(uniforms.level.value, "--c-sheet-3");
        put(uniforms.ink.value, "--c-ink"); put(uniforms.line.value, "--c-ink-2"); put(uniforms.side.value, "--c-sheet-3");
        // The rule of the person is magenta, as everywhere in the app. A usual mark is not.
        const rule = limit?.own ? "--c-yours" : "--c-doubt";
        put(uniforms.over.value, rule); put(wood.uniforms.colour!.value as Color, rule);
        const sheet = new Color();
        put(sheet, "--c-sheet");
        uniforms.dark.value = isDark(sheet) ? 1 : 0;
      },
      under: ({ from, to }) => (age < Infinity || gone < 1 ? null : hit(from, to)),
      held: [ground, material, wood, { dispose: () => posts.geometry.dispose() }],
      end: () => board.end(),
    };
  }, heard);

  return {
    ...stage,
    look: (at) => stage.look(at === "side" ? SIDE : ABOVE),
    mark: (places) => {
      marks = places;
      wants.fill(0);
      if (places.length === 1) wants[places[0]!] = LIFT;
      stage.ask();
    },
    go: (plots, fence) => {
      limit = fence;
      from = now;
      to = plots.map((p) => ({ share: p.share, gain: p.gain ?? 0 }));
      gone = 0;
      scaled();
      stage.ask();
    },
  };
}

/** A box of wood as triangles, without its underside. */
function block(at: number[], facing: number[], x1: number, x2: number, y1: number, y2: number, z1: number, z2: number): void {
  const face = (a: number[], b: number[], c: number[], d: number[], n: number[]) => { for (const p of [a, b, c, a, c, d]) { at.push(...p); facing.push(...n); } };
  face([x1, y2, z1], [x1, y2, z2], [x2, y2, z2], [x2, y2, z1], [0, 1, 0]);
  face([x1, y2, z2], [x1, y1, z2], [x2, y1, z2], [x2, y2, z2], [0, 0, 1]);
  face([x2, y2, z1], [x2, y1, z1], [x1, y1, z1], [x1, y2, z1], [0, 0, -1]);
  face([x2, y2, z2], [x2, y1, z2], [x2, y1, z1], [x2, y2, z1], [1, 0, 0]);
  face([x1, y2, z1], [x1, y1, z1], [x1, y1, z2], [x1, y2, z2], [-1, 0, 0]);
}

const VERTEX = /* glsl */ `
  attribute vec3 facing; attribute vec4 about;
  varying vec3 vFacing; varying vec4 vAbout; varying vec2 vAt;
  void main() {
    vFacing = facing; vAbout = about; vAt = position.xz;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }`;

const GROUND = /* glsl */ `
  uniform float every; uniform float most; uniform float dark; uniform float depth; uniform float stands; uniform vec3 light;
  uniform vec3 gain1; uniform vec3 gain2; uniform vec3 loss1; uniform vec3 loss2; uniform vec3 level; uniform vec3 ink; uniform vec3 line; uniform vec3 side; uniform vec3 over;
  varying vec3 vFacing; varying vec4 vAbout; varying vec2 vAt;
  ${LINES}
  void main() {
    float h = vAbout.x;
    if (vAbout.y > 0.5) {
      // The colours of the sectors' land: the further from what was paid, the stronger.
      float part = clamp(ceil(abs(h) / every) / most, 0.0, 1.0);
      vec3 top = vAbout.w > 0.5 ? level : h >= 0.0 ? mix(gain1, gain2, part) : mix(loss1, loss2, part);
      if (vAbout.z > 0.5) top = mix(top, over, lineAt(vAt.x + vAt.y, 0.16, 2.0) * 0.75 + 0.10);
      gl_FragColor = vec4(top, 1.0);
      return;
    }
    float lit = dot(vFacing, light);
    vec3 cut = side * (1.0 + lit * mix(0.16, 0.34, dark) - 0.05);
    cut = mix(cut, line, lineAt(h, every, 1.0) * 0.30);
    cut = mix(cut, ink, zeroAt(h, 2.2) * 0.9 * stands);
    gl_FragColor = vec4(cut, 1.0);
  }`;

const PLAIN = /* glsl */ `
  attribute vec3 facing; varying vec3 vFacing;
  void main() { vFacing = facing; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`;
const WOOD = /* glsl */ `
  uniform vec3 colour; uniform vec3 light; uniform float dark; varying vec3 vFacing;
  void main() { gl_FragColor = vec4(colour * (0.92 + 0.16 * dot(vFacing, light)), 1.0); }`;
