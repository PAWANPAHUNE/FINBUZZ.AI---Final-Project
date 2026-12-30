// The relief in three dimensions. Only this file needs three.js, and it is loaded only when the
// relief is shown. The stage under it draws when something changed, and nothing while it stands.
import { BufferAttribute, BufferGeometry, Color, DataTexture, DoubleSide, FloatType, Mesh, RGFormat, ShaderMaterial, Sphere, Vector2, Vector3 } from "three";
import { depthOf, isDark, lightOf, LINES, stageOf, type Heard } from "../land/stage";
import { DEEP, WIDE } from "../land/view";
import { hit, nearest, type Land, type Place, type Ray } from "./field";
import { ABOVE, formOf, GROWS_OVER, grownAt, roomOf, SIDE } from "./form";
import { Labels } from "./labels";

export interface Words {
  sectors: string[];
  weeks: string[];
  /** The figure of a place as text. */
  say: (place: Place) => { head: string; under: string };
  /** A height of the scale as text. */
  level: (value: number) => string;
}

export interface View {
  turn: (degrees: number) => void;
  tilt: (degrees: number) => void;
  look: (from: "side" | "above") => void;
  mark: (places: Place[]) => void;
  /** Lets the land grow again, week by week, in so many milliseconds. */
  build: (ms: number) => void;
  /** Which way a key goes on the land as it is turned now. */
  way: (x: number, y: number) => { sector: number; week: number };
  end: () => void;
}

export interface More {
  /** Milliseconds over which it grows week by week when it is first shown. 0: it stands at once. */
  build?: number;
  /** The newest week that stands while it grows; null when it is whole. */
  week?: (week: number | null) => void;
}

/** Fine steps. With eleven sectors and 26 weeks this stays under 17,000 triangles. */
const PER_SECTOR = 8, PER_WEEK = 4;
/** The place under the pointer rises by so much, a twentieth of the land's height, and its lines go
 *  with it: they are drawn at the true height, not at the raised one. */
const LIFT = 0.2, LIFT_WIDE = 0.55, LIFT_MS = 90, LIFTS = 3;

export function mount(box: HTMLElement, canvas: HTMLCanvasElement, svg: SVGSVGElement, land: Land, words: Words, heard: Heard<Place>, more: More = {}): View {
  const { scale, floor, middle, points } = formOf(land), last = land.weeks - 1, whole = last + GROWS_OVER;
  const lifts = Array.from({ length: LIFTS }, () => new Vector3());
  const uniforms = {
    front: { value: more.build ? 0 : whole }, soft: { value: GROWS_OVER }, middle: { value: middle }, scale: { value: scale }, every: { value: land.step },
    bands: { value: Math.max(1, Math.ceil(Math.max(land.high, -land.low) / land.step)) }, light: { value: new Vector3() }, dark: { value: 0 }, depth: { value: 1 },
    figures: { value: figuresOf(land) }, toWorld: { value: new Vector2((land.sectors - 1) / WIDE, (land.weeks - 1) / DEEP) }, lifts: { value: lifts },
    gain1: { value: new Color() }, gain2: { value: new Color() }, loss1: { value: new Color() }, loss2: { value: new Color() },
    ink: { value: new Color() }, line: { value: new Color() }, side: { value: new Color() },
  };
  const material = new ShaderMaterial({ uniforms, vertexShader: VERTEX, fragmentShader: LAND, side: DoubleSide });
  const cut = new ShaderMaterial({ uniforms, vertexShader: VERTEX, fragmentShader: CUT, side: DoubleSide });
  const top = surface(land), walls = edges(land, floor);
  let labels: Labels | null = null, marks: Place[] = [];
  let grown = more.build ? 0 : 1, over = more.build ?? 0, told = -1;
  /** The place that each lift stands at, and how high it shall go. */
  const wants = lifts.map(() => 0);

  const xOf = (u: number) => (land.sectors > 1 ? u / (land.sectors - 1) - 0.5 : 0) * WIDE, zOf = (v: number) => (land.weeks > 1 ? v / last - 0.5 : 0) * DEEP;
  const liftAt = (x: number, z: number) => lifts.reduce((sum, l) => sum + l.z * Math.exp(-((x - l.x) ** 2 + (z - l.y) ** 2) / LIFT_WIDE ** 2), 0);
  const world = (u: number, value: number, v: number) => new Vector3(xOf(u), (value - middle) * scale, zOf(v));
  /** The top of a place as it stands now: while the land grows, and when it is raised. */
  const topOf = (at: Place) => {
    const x = xOf(at.sector), z = zOf(at.week);
    return new Vector3(x, (land.at(at.sector, at.week) * grownAt(uniforms.front.value, at.week) - middle) * scale + liftAt(x, z), z);
  };

  const stage = stageOf<Place>(box, canvas, svg, SIDE, (s) => {
    /** A line of sight in sectors, figures and weeks, as long as the land is wide. */
    const sight = (to: Vector3): Ray => {
      const eye = s.eye(), way = to.clone().sub(eye).normalize(), far = eye.length(), reach = Math.hypot(WIDE, DEEP);
      const at = (t: number): [number, number, number] => {
        const p = eye.clone().addScaledVector(way, t);
        return [(p.x / WIDE + 0.5) * (land.sectors - 1), p.y / scale + middle, (p.z / DEEP + 0.5) * last];
      };
      return { from: at(far - reach), to: at(far + reach) };
    };
    const isHidden = (at: Place): boolean => {
      const found = hit(land, sight(world(at.sector, land.at(at.sector, at.week), at.week)));
      return !!found && Math.hypot(found.u - at.sector, found.v - at.week) > 0.7;
    };
    labels = new Labels(svg, land, words);
    return {
      things: [new Mesh(top, material), new Mesh(walls, cut)],
      points: () => points,
      room: roomOf,
      move: (ms) => {
        let moves = false;
        if (grown < 1) {
          grown = Math.min(1, grown + ms / over);
          // The front goes evenly, so that a week takes as long as any other.
          uniforms.front.value = grown * whole;
          const week = grown < 1 ? Math.min(last, Math.floor(uniforms.front.value)) : null;
          if (week !== told) { told = week ?? -1; more.week?.(week); }
          moves = grown < 1;
        }
        const part = 1 - Math.exp(-ms / LIFT_MS);
        lifts.forEach((l, n) => {
          const left = wants[n]! - l.z;
          l.z = Math.abs(left) < 0.002 ? wants[n]! : l.z + left * part;
          moves ||= l.z !== wants[n];
        });
        return moves;
      },
      looked: (camera, now) => { lightOf(camera, uniforms.light.value); uniforms.depth.value = depthOf(now); },
      words: (size, now) => labels!.place({ world, topOf, onScreen: s.onScreen, ...now, floor, ...size, marks: grown < 1 ? [] : marks, isHidden }),
      measure: () => labels!.measure(),
      paint: (put) => {
        put(uniforms.gain1.value, "--chart-heat-gain-1"); put(uniforms.gain2.value, "--chart-heat-gain-2");
        put(uniforms.loss1.value, "--chart-heat-loss-1"); put(uniforms.loss2.value, "--chart-heat-loss-2");
        put(uniforms.ink.value, "--c-ink"); put(uniforms.line.value, "--c-ink-2"); put(uniforms.side.value, "--c-sheet-3");
        const sheet = new Color();
        put(sheet, "--c-sheet");
        uniforms.dark.value = isDark(sheet) ? 1 : 0;
      },
      under: ({ to }) => {
        if (grown < 1) return null;
        const found = hit(land, sight(to));
        return found && nearest(land, found.u, found.v);
      },
      held: [top, walls, material, cut, uniforms.figures.value],
    };
  }, heard);

  return {
    ...stage,
    look: (from) => stage.look(from === "side" ? SIDE : ABOVE),
    build: (ms) => { grown = 0; over = ms; uniforms.front.value = 0; stage.ask(); },
    mark: (places) => {
      marks = places;
      // One place is what somebody points at. Two are the pins of the newest week, which lie flat.
      const at = places.length === 1 ? places[0]! : null;
      const [x, z] = at ? [xOf(at.sector), zOf(at.week)] : [NaN, NaN];
      const held = lifts.findIndex((l) => l.x === x && l.y === z);
      wants.fill(0);
      if (at) {
        // The lowest one goes to the new place; the one before sinks where it stood.
        const n = held >= 0 ? held : lifts.reduce((low, l, k) => (l.z < lifts[low]!.z ? k : low), 0);
        if (n !== held) lifts[n]!.set(x, z, 0);
        wants[n] = LIFT;
      }
      stage.ask();
    },
    way: (x, y) => {
      const quarter = ((Math.round(stage.now().turn / 90) % 4) + 4) % 4;
      const [sector, week] = [[x, y], [y, -x], [-x, -y], [-y, x]][quarter]!;
      return { sector: sector! || 0, week: week! || 0 };
    },
  };
}

// ---------- The form ----------

/** The figures and their slopes for the graphics chip: it works out the land for each dot by itself,
 *  so lines and light are as exact close by as from afar. */
function figuresOf(land: Land): DataTexture {
  const held = new Float32Array(land.sectors * land.weeks * 2);
  for (let j = 0; j < land.weeks; j++) for (let i = 0; i < land.sectors; i++) {
    const v = land.at(i, j);
    held.set([Number.isNaN(v) ? 0 : v, land.slope(i, j)], (j * land.sectors + i) * 2);
  }
  const made = new DataTexture(held, land.sectors, land.weeks, RGFormat, FloatType);
  made.needsUpdate = true;
  return made;
}

/** The land itself. A cell beside a week without a price is left open. */
function surface(land: Land): BufferGeometry {
  const across = (land.sectors - 1) * PER_SECTOR + 1, down = (land.weeks - 1) * PER_WEEK + 1;
  const position = new Float32Array(across * down * 3), about = new Float32Array(across * down * 2), when = new Float32Array(across * down * 2), index: number[] = [];
  for (let y = 0; y < down; y++) for (let x = 0; x < across; x++) {
    const u = x / PER_SECTOR, v = y / PER_WEEK, n = y * across + x, h = land.height(u, v);
    position.set([(u / (land.sectors - 1) - 0.5) * WIDE, h - (land.low + land.high) / 2, (v / (land.weeks - 1) - 0.5) * DEEP], n * 3);
    about.set([u, v], n * 2);
    when.set([v, 1], n * 2);
    if (x && y && ![h, position[(n - 1) * 3 + 1]!, position[(n - across) * 3 + 1]!, position[(n - across - 1) * 3 + 1]!].some(Number.isNaN)) {
      index.push(n - across - 1, n - 1, n, n - across - 1, n, n - across);
    }
  }
  return geometry(position, about, new Float32Array(across * down * 2), when, index);
}

/** The four sides where the land is cut: on the one in front the newest week stands as a profile. */
function edges(land: Land, floor: number): BufferGeometry {
  const position: number[] = [], uv: number[] = [], slope: number[] = [], when: number[] = [], index: number[] = [];
  const middle = (land.low + land.high) / 2, lastU = land.sectors - 1, lastV = land.weeks - 1;
  const side = (count: number, at: (t: number) => [number, number], nx: number, nz: number) => {
    for (let k = 0; k <= count; k++) {
      const [u, v] = at(k / count), h = land.height(u, v), first = position.length / 3;
      const x = (u / lastU - 0.5) * WIDE, z = (v / lastV - 0.5) * DEEP, known = !Number.isNaN(h);
      position.push(x, (known ? h : floor) - middle, z, x, floor - middle, z);
      uv.push(known ? h : floor, known ? h : floor, known ? h : floor, floor);
      slope.push(nx, nz, nx, nz);
      // The upper edge grows with its week, the underside stays.
      when.push(v, known ? 1 : 0, v, 0);
      if (k) index.push(first - 2, first - 1, first, first, first - 1, first + 1);
    }
  };
  side(lastU * PER_SECTOR, (t) => [t * lastU, lastV], 0, 1);
  side(lastU * PER_SECTOR, (t) => [t * lastU, 0], 0, -1);
  side(lastV * PER_WEEK, (t) => [0, t * lastV], -1, 0);
  side(lastV * PER_WEEK, (t) => [lastU, t * lastV], 1, 0);
  return geometry(new Float32Array(position), new Float32Array(uv), new Float32Array(slope), new Float32Array(when), index);
}

function geometry(position: Float32Array, about: Float32Array, slope: Float32Array, when: Float32Array, index: number[]): BufferGeometry {
  const made = new BufferGeometry();
  made.setAttribute("position", new BufferAttribute(position, 3));
  made.setAttribute("about", new BufferAttribute(about, 2));
  made.setAttribute("slope", new BufferAttribute(slope, 2));
  made.setAttribute("when", new BufferAttribute(when, 2));
  made.setIndex(index);
  // Given, because three.js cannot work it out over a place without a price.
  made.boundingSphere = new Sphere(new Vector3(), WIDE + DEEP);
  return made;
}

// ---------- The look ----------

const VERTEX = /* glsl */ `
  attribute vec2 about; attribute vec2 slope; attribute vec2 when;
  uniform float scale; uniform float middle; uniform float front; uniform float soft; uniform vec3 lifts[3];
  varying vec2 vAbout; varying vec2 vSlope; varying float vGrown; varying vec2 vLift;
  void main() {
    // Each week grows out of the level of the Nifty 50, up or down, when the front has come to it.
    float t = clamp((front - when.x) / soft, 0.0, 1.0);
    vGrown = 1.0 - (1.0 - t) * (1.0 - t) * (1.0 - t);
    float part = mix(1.0, vGrown, when.y);
    float y = ((position.y + middle) * part - middle) * scale;
    vLift = vec2(0.0);
    for (int n = 0; n < 3; n++) {
      vec2 off = position.xz - lifts[n].xy;
      float up = lifts[n].z * exp(-dot(off, off) / ${(LIFT_WIDE ** 2).toFixed(4)}) * when.y;
      y += up;
      vLift -= 2.0 * off / ${(LIFT_WIDE ** 2).toFixed(4)} * up;
    }
    vAbout = about; vSlope = slope;
    if (slope != vec2(0.0)) vAbout = vec2(about.x * vGrown, about.y * part);
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position.x, y, position.z, 1.0);
  }`;

const LAND = /* glsl */ `
  uniform float every; uniform float bands; uniform float scale; uniform float dark; uniform float depth; uniform vec3 light;
  uniform vec3 gain1; uniform vec3 gain2; uniform vec3 loss1; uniform vec3 loss2; uniform vec3 ink; uniform vec3 line; uniform vec3 side;
  uniform highp sampler2D figures; uniform vec2 toWorld;
  varying vec2 vAbout; varying float vGrown; varying vec2 vLift;
  ${LINES}
  // The course of one sector and how steep it is: the same curve as in field.ts.
  vec2 course(int i, int j, float t) {
    vec2 a = texelFetch(figures, ivec2(i, j), 0).rg, b = texelFetch(figures, ivec2(i, j + 1), 0).rg;
    float t2 = t * t, t3 = t2 * t;
    return vec2(
      (2.0 * t3 - 3.0 * t2 + 1.0) * a.x + (t3 - 2.0 * t2 + t) * a.y + (3.0 * t2 - 2.0 * t3) * b.x + (t3 - t2) * b.y,
      (6.0 * t2 - 6.0 * t) * (a.x - b.x) + (3.0 * t2 - 4.0 * t + 1.0) * a.y + (3.0 * t2 - 2.0 * t) * b.y);
  }
  void main() {
    ivec2 last = textureSize(figures, 0) - 2;
    vec2 uv = max(vAbout, vec2(0.0));
    ivec2 cell = clamp(ivec2(floor(uv)), ivec2(0), last);
    vec2 t = uv - vec2(cell);
    vec2 a = course(cell.x, cell.y, t.y), b = course(cell.x + 1, cell.y, t.y);
    float s = t.x * t.x * (3.0 - 2.0 * t.x);
    float h = mix(a.x, b.x, s) * vGrown, stands = smoothstep(0.0, 0.25, vGrown);
    vec2 steep = vec2((b.x - a.x) * 6.0 * t.x * (1.0 - t.x), mix(a.y, b.y, s)) * toWorld * scale * vGrown + vLift;
    // The same sum as tint() in field.ts.
    float band = floor(h / every + 1e-4), part = clamp((h >= -1e-4 ? band + 1.0 : -band) / bands, 0.0, 1.0);
    vec3 land = h >= -1e-4 ? mix(gain1, gain2, part) : mix(loss1, loss2, part);
    // Where no week has grown yet lies the bare sheet.
    land = mix(side, land, stands);
    // Level land has the colour of its token. A slope is lighter or darker than that.
    float shade = clamp(dot(normalize(vec3(-steep.x, 1.0, -steep.y)), light) - light.y, -1.0, 1.0);
    land *= 1.0 + shade * mix(shade < 0.0 ? 0.50 : 0.12, 0.62, dark) * depth;
    land = mix(land, line, lineAt(uv.x, 1.0, 1.0) * mix(0.18, 0.22, dark));
    land = mix(land, line, lineAt(h, every, 1.1) * mix(0.52, 0.46, dark) * stands);
    land = mix(land, ink, zeroAt(h, 2.4) * 0.92 * stands);
    gl_FragColor = vec4(land, 1.0);
  }`;

const CUT = /* glsl */ `
  uniform float every; uniform vec3 side; uniform vec3 ink; uniform vec3 line; uniform vec3 light; uniform float dark;
  varying vec2 vAbout; varying vec2 vSlope; varying float vGrown; varying vec2 vLift;
  ${LINES}
  void main() {
    float lit = dot(vec3(vSlope.x, 0.0, vSlope.y), light);
    vec3 cut = side * (1.0 + lit * mix(0.10, 0.28, dark) - 0.03);
    cut = mix(cut, line, lineAt(vAbout.y, every, 1.0) * 0.22);
    cut = mix(cut, ink, zeroAt(vAbout.y, 2.0) * 0.8);
    cut = mix(cut, ink, 1.0 - smoothstep(1.0, 2.2, (vAbout.x - vAbout.y) / max(fwidth(vAbout.y), 1e-5)));
    gl_FragColor = vec4(cut, 1.0);
  }`;
