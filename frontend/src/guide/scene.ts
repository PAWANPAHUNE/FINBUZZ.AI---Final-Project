// The guide in three dimensions. Loaded only when the guide is shown.
import { BufferAttribute, BufferGeometry, Color, DoubleSide, Mesh, ShaderMaterial, Sphere, Vector3 } from "three";
import { Board, LINE, r, show, type Text } from "../land/board";
import { depthOf, isDark, lightOf, LINES, stageOf, type Heard } from "../land/stage";
import { DEEP, WIDE, type Room, type Seen, type Size } from "../land/view";
import { cornersOf, landOf, routeOf, scaleOf, UNDER, wrapped, type Spot } from "./hills";

export interface View {
  turn: (degrees: number) => void;
  look: (from: "side" | "above") => void;
  /** The place one stands at: the route is lit up to it. */
  stand: (n: number) => void;
  end: () => void;
}

const SIDE: Seen = { turn: -16, tilt: 43 }, ABOVE: Seen = { turn: 0, tilt: 89.5 };
const roomOf = ({ width }: Size): Room => (width < 560 ? { left: 10, right: 10, top: 34, under: 14 } : { left: 24, right: 24, top: 44, under: 22 });
const ACROSS = 120, DOWN = 84, HALF = 0.05, OVER = 0.035;
const LIT_MS = 170, NEAR_PX = 26, LIFT_MS = 90;

export function mount(box: HTMLElement, canvas: HTMLCanvasElement, svg: SVGSVGElement, spots: Spot[], names: string[], been: boolean[], first: number, heard: Heard<number>, draw = 0): View {
  const height = landOf(spots), scale = scaleOf(spots.map((p) => p.count)), last = spots.length - 1;
  let lit = draw ? 0 : first, wanted = first, drawn = draw ? 0 : last + 1, lift = 0;
  const uniforms = {
    light: { value: new Vector3() }, depth: { value: 1 }, dark: { value: 0 }, most: { value: Math.max(1, ...spots.map((p) => p.count)) },
    low: { value: new Color() }, high: { value: new Color() }, line: { value: new Color() }, ink: { value: new Color() }, side: { value: new Color() }, press: { value: new Color() }, sheet: { value: new Color() },
    lit: { value: lit }, drawn: { value: drawn },
  };
  const ground = new BufferGeometry(), cut = new BufferGeometry(), way = new BufferGeometry();
  surface(ground, height, scale);
  edges(cut, height, scale);
  ribbon(way, spots, height, scale);
  for (const g of [ground, cut, way]) g.boundingSphere = new Sphere(new Vector3(), WIDE + DEEP);
  const hill = new ShaderMaterial({ uniforms, vertexShader: VERTEX, fragmentShader: HILL }), wall = new ShaderMaterial({ uniforms, vertexShader: VERTEX, fragmentShader: WALL, side: DoubleSide });
  const path = new ShaderMaterial({ uniforms, vertexShader: PATH_V, fragmentShader: PATH, side: DoubleSide, transparent: true, depthWrite: false });
  const wayMesh = new Mesh(way, path);
  wayMesh.renderOrder = 1;

  const board = new Board(svg);
  const dots = spots.map((_, n) => { const el = board.make("circle", been[n] ? "stop been" : "stop"); el.setAttribute("r", "5.5"); return el; });
  const words = names.map((name) => wrapped(name).map((says) => board.text(says, "place")));
  const flag = { stem: board.make("path", "stem"), dot: board.make("circle", "dot"), lines: [board.text("", "pin")] as Text[] };
  flag.dot.setAttribute("r", "8");
  const topOf = (n: number) => new Vector3(spots[n]!.x, spots[n]!.count * scale, spots[n]!.z);

  const stage = stageOf<number>(box, canvas, svg, SIDE, (s) => {
    let at: { x: number; y: number }[] = [];
    /** Whether a hill stands before a place. */
    const isHidden = (n: number): boolean => {
      const p = topOf(n), eye = s.eye(), way = eye.clone().sub(p).normalize();
      for (let t = 0.35; t < 8; t += 0.25) {
        const q = p.clone().addScaledVector(way, t);
        if (Math.abs(q.x) > WIDE / 2 || Math.abs(q.z) > DEEP / 2) return false;
        if (height(q.x, q.z) * scale > q.y + 0.02) return true;
      }
      return false;
    };
    return {
      things: [new Mesh(ground, hill), new Mesh(cut, wall), wayMesh],
      points: () => cornersOf(spots, scale),
      room: roomOf,
      move: (ms) => {
        let moves = false;
        if (drawn < last + 1) { drawn = Math.min(last + 1, drawn + ((last + 1) * ms) / draw); moves = true; }
        // The light goes along the way, not through the air: a long way takes a little longer.
        const to = Math.min(wanted, drawn), left = to - lit;
        if (Math.abs(left) > 0.01) { lit += left * (1 - Math.exp(-ms / LIT_MS)); moves = true; } else lit = to;
        const up = 1 - lift;
        lift = Math.abs(up) < 0.01 ? 1 : lift + up * (1 - Math.exp(-ms / LIFT_MS));
        uniforms.lit.value = lit; uniforms.drawn.value = drawn;
        return moves || lift !== 1;
      },
      looked: (camera, now) => { lightOf(camera, uniforms.light.value); uniforms.depth.value = depthOf(now); },
      words: (size) => {
        board.begin(size);
        at = spots.map((_, n) => s.onScreen(topOf(n)));
        const isAt = Math.min(wanted, Math.floor(drawn));
        board.say(flag.lines[0]!, names[isAt]!);
        board.pin(flag.lines, flag.stem, flag.dot, at[isAt]!, 16 + 16 * lift);
        dots.forEach((el, n) => {
          const p = at[n]!, on = n !== isAt && drawn >= n;
          show(el, on);
          el.setAttribute("cx", r(p.x)); el.setAttribute("cy", r(p.y));
          el.classList.toggle("lit", n <= lit + 0.05);
          el.classList.toggle("behind", on && isHidden(n));
          if (on) board.keep({ left: p.x - 7, right: p.x + 7, top: p.y - 7, bottom: p.y + 7 });
        });
        words.forEach((lines, n) => {
          const p = at[n]!, tall = (lines.length - 1) * LINE, wide = Math.max(...lines.map((l) => l.wide)) / 2 + 13;
          if (n === isAt || drawn < n) return lines.forEach((l) => show(l.el, false));
          // Above, below, to the right, to the left: the first that has room.
          if (board.put(lines, p.x, p.y - 13 - tall)) return;
          if (board.put(lines, p.x, p.y + 23)) return;
          if (board.put(lines, p.x + wide, p.y + 5 - tall / 2)) return;
          board.put(lines, p.x - wide, p.y + 5 - tall / 2);
        });
      },
      measure: () => board.measure(),
      paint: (put) => {
        put(uniforms.low.value, "--c-sheet-2"); put(uniforms.high.value, "--c-ink-3"); put(uniforms.line.value, "--c-ink-2"); put(uniforms.ink.value, "--c-ink");
        put(uniforms.side.value, "--c-sheet-3"); put(uniforms.press.value, "--c-press"); put(uniforms.sheet.value, "--c-sheet");
        uniforms.dark.value = isDark(uniforms.sheet.value) ? 1 : 0;
      },
      // The nearest place on the screen: a dot is easier to meet than a summit.
      under: ({ to }) => {
        const p = s.onScreen(to.clone());
        let best: number | null = null, near = Infinity;
        at.forEach((q, n) => { const far = Math.hypot(q.x - p.x, q.y - p.y); if (far < near) { near = far; best = n; } });
        return near < NEAR_PX * 2 ? best : null;
      },
      held: [ground, cut, way, hill, wall, path],
      end: () => board.end(),
    };
  }, heard);
  return {
    ...stage,
    look: (from) => stage.look(from === "side" ? SIDE : ABOVE),
    stand: (n) => { if (n !== wanted) { wanted = n; lift = 0; } stage.ask(); },
  };
}

// ---------- The form ----------

type Height = (x: number, z: number) => number;

function surface(into: BufferGeometry, height: Height, scale: number): void {
  const wide = ACROSS + 1, position = new Float32Array(wide * (DOWN + 1) * 3), facing = new Float32Array(position.length), value = new Float32Array(position.length / 3), index: number[] = [];
  const e = 0.01, n = new Vector3();
  for (let j = 0; j <= DOWN; j++) for (let i = 0; i <= ACROSS; i++) {
    const x = (i / ACROSS - 0.5) * WIDE, z = (j / DOWN - 0.5) * DEEP, h = height(x, z), k = j * wide + i;
    n.set((-(height(x + e, z) - h) / e) * scale, 1, (-(height(x, z + e) - h) / e) * scale).normalize();
    position.set([x, h * scale, z], k * 3);
    facing.set([n.x, n.y, n.z], k * 3);
    value[k] = h;
    if (i && j) index.push(k - wide - 1, k - 1, k, k - wide - 1, k, k - wide);
  }
  put(into, position, facing, value, index);
}

function edges(into: BufferGeometry, height: Height, scale: number): void {
  const position: number[] = [], facing: number[] = [], value: number[] = [], index: number[] = [];
  const side = (x1: number, z1: number, x2: number, z2: number, nx: number, nz: number) => {
    for (let k = 0; k <= ACROSS; k++) {
      const t = k / ACROSS, x = (x1 + (x2 - x1) * t) * WIDE, z = (z1 + (z2 - z1) * t) * DEEP, h = height(x, z), first = position.length / 3;
      position.push(x, h * scale, z, x, -UNDER, z);
      facing.push(nx, 0, nz, nx, 0, nz);
      value.push(0, 1);
      if (k) index.push(first - 2, first - 1, first, first, first - 1, first + 1);
    }
  };
  side(-0.5, 0.5, 0.5, 0.5, 0, 1); side(0.5, 0.5, 0.5, -0.5, 1, 0); side(0.5, -0.5, -0.5, -0.5, 0, -1); side(-0.5, -0.5, -0.5, 0.5, -1, 0);
  put(into, new Float32Array(position), new Float32Array(facing), new Float32Array(value), index);
}

/** The route as a ribbon that lies on the land. */
function ribbon(into: BufferGeometry, spots: Spot[], height: Height, scale: number): void {
  const route = routeOf(spots, 26), position: number[] = [], facing: number[] = [], value: number[] = [], index: number[] = [];
  let far = 0;
  route.forEach((p, n) => {
    const a = route[Math.max(0, n - 1)]!, b = route[Math.min(route.length - 1, n + 1)]!, long = Math.hypot(b.x - a.x, b.z - a.z) || 1;
    const nx = -(b.z - a.z) / long, nz = (b.x - a.x) / long, first = position.length / 3;
    if (n) far += Math.hypot(p.x - a.x, p.z - a.z);
    for (const way of [-1, 1]) {
      const x = p.x + nx * HALF * way, z = p.z + nz * HALF * way;
      position.push(x, height(x, z) * scale + OVER, z);
      // The distance, and which side of the ribbon.
      facing.push(far, way, 0);
      value.push(p.at);
    }
    if (n) index.push(first - 2, first - 1, first, first, first - 1, first + 1);
  });
  put(into, new Float32Array(position), new Float32Array(facing), new Float32Array(value), index);
}

function put(into: BufferGeometry, position: Float32Array, facing: Float32Array, value: Float32Array, index: number[]): void {
  into.setAttribute("position", new BufferAttribute(position, 3));
  into.setAttribute("facing", new BufferAttribute(facing, 3));
  into.setAttribute("value", new BufferAttribute(value, 1));
  into.setIndex(index);
}

const VERTEX = /* glsl */ `
  attribute vec3 facing; attribute float value; varying vec3 vFacing; varying float vValue;
  void main() { vFacing = facing; vValue = value; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`;
const HILL = /* glsl */ `
  uniform vec3 low; uniform vec3 high; uniform vec3 line; uniform vec3 light; uniform float dark; uniform float depth; uniform float most;
  varying vec3 vFacing; varying float vValue;
  ${LINES}
  void main() {
    vec3 land = mix(low, high, clamp(floor(max(vValue, 0.0) + 0.02) / most, 0.0, 1.0));
    float shade = clamp(dot(normalize(vFacing), light) - light.y, -1.0, 1.0);
    land *= 1.0 + shade * mix(shade < 0.0 ? 0.42 : 0.10, 0.75, dark) * depth;
    // One line for each service, a little under its summit, or that would be a speck.
    float on = vValue > 0.5 ? lineAt(vValue + 0.06, 1.0, 1.0) : 0.0;
    gl_FragColor = vec4(mix(land, line, on * mix(0.42, 0.40, dark)), 1.0);
  }`;
const WALL = /* glsl */ `
  uniform vec3 side; uniform vec3 ink; uniform vec3 light; uniform float dark; varying vec3 vFacing; varying float vValue;
  void main() {
    vec3 cut = side * (1.0 + dot(vFacing, light) * mix(0.14, 0.30, dark) - 0.04);
    gl_FragColor = vec4(mix(cut, ink, 1.0 - smoothstep(0.8, 1.8, vValue / max(fwidth(vValue), 1e-5))), 1.0);
  }`;
const PATH_V = /* glsl */ `
  attribute vec3 facing; attribute float value; varying vec3 vFacing; varying float vValue;
  void main() { vFacing = facing; vValue = value; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); gl_Position.z -= 0.002 * gl_Position.w; }`;
const PATH = /* glsl */ `
  uniform vec3 press; uniform vec3 sheet; uniform float lit; uniform float drawn; varying vec3 vFacing; varying float vValue;
  void main() {
    if (vValue > drawn) discard;
    float edge = 1.0 - smoothstep(0.7, 1.0, abs(vFacing.y));
    // What lies behind one is a whole line, what lies ahead a broken one.
    float dash = smoothstep(0.42, 0.5, abs(fract(vFacing.x * 3.2) - 0.5) + 0.22);
    float walked = 1.0 - smoothstep(lit - 0.01, lit + 0.01, vValue);
    gl_FragColor = vec4(press, edge * mix((1.0 - dash) * 0.75, 1.0, walked));
  }`;
