// Quicksilver and gold, drawn in one pass: the polished metal of the chosen look
// (`frontend/design/v2/b/drop.js`), here on a clear ground so that the page's own light stays.
// Everything is a path of round points. Paths of one metal flow together where they come close.

/** x, y, radius, in pixels of the page. */
export type Point = readonly [x: number, y: number, r: number];
export interface Shape {
  id: string;
  path: readonly Point[];
  gold?: boolean;
  /** 1: a calm bright top on which dark words can stand. */
  lift?: number;
  /** Where it comes from when it is new. Without it, it grows in its place. */
  from?: readonly Point[];
  /** Milliseconds it waits at its first arrival. */
  wait?: number;
}

const MOST = 96;
const VERTEX = `#version 300 es
void main(){ vec2 v = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2); gl_Position = vec4(v * 2.0 - 1.0, 0.0, 1.0); }`;
const FRAGMENT = `#version 300 es
precision highp float;
uniform vec2 size; uniform float scale, light; uniform int many;
uniform vec4 at[${MOST}];   // from x, y to x, y
uniform vec4 of[${MOST}];   // radius there and there, metal (0 silver, 1 gold; 2 more: goes on from the last), lift
uniform vec2 soft; uniform vec3 silver[4], gold[4];
out vec4 colour;

float box(vec2 p, vec2 h, float s){ vec2 d = abs(p) - h; return 1.0 - smoothstep(-s, s, max(d.x, d.y)); }
mat2 turn(float a){ float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }

// What the surface sees: a small dark room, a soft light above in two leaves, a tall one at the right,
// a window behind the viewer and the table below. n is the tilt of the surface.
float room(vec2 n, vec2 where){
  float nz = sqrt(max(1.0 - dot(n, n), 0.0));
  vec3 r = vec3(2.0 * nz * n, 2.0 * nz * nz - 1.0), o = vec3(where.x * 1.5, where.y * 0.9, 0.0);
  float v = 0.02;
  if (r.y > 0.02) {
    float t = (1.35 - o.y) / r.y, s = 0.05 + 0.05 * t;
    vec2 h = turn(0.3) * (o.xz + t * r.xz - vec2(-0.35 + 0.55 * sin(light), 0.55));
    v += (box(h - vec2(-0.66, 0.0), vec2(0.6, 0.62), s) + 0.82 * box(h - vec2(0.66, 0.0), vec2(0.6, 0.62), s)) * 1.25 / (1.0 + 0.1 * t * t);
  }
  if (r.x > 0.02) {
    float t = (2.1 - o.x) / r.x; vec2 h = o.yz + t * r.yz - vec2(0.25, 0.3 + 0.25 * cos(light * 0.8));
    v += 0.95 * box(h, vec2(1.25, 0.2), 0.05 + 0.03 * t) / (1.0 + 0.05 * t * t);
  }
  if (r.x < -0.02) {
    float t = (-2.6 - o.x) / r.x; vec2 h = o.yz + t * r.yz - vec2(-0.1, 0.1);
    v += 0.42 * box(h, vec2(0.8, 0.55), 0.35) / (1.0 + 0.05 * t * t);
  }
  if (r.z > 0.0) { vec2 h = o.xy + 2.4 / max(r.z, 0.05) * r.xy - vec2(-0.5, 0.9); v += 0.3 * exp(-dot(h, h) * 0.3); }
  if (r.y < 0.0) { float t = (-0.75 - o.y) / min(r.y, -0.02); vec2 h = o.xz + t * r.xz - vec2(-0.4, 0.4); v += 0.25 * exp(-0.09 * dot(h, h)); }
  return mix(v, 0.1 + 0.75 * smoothstep(-0.7, 0.9, n.y + 0.3 * n.x), smoothstep(0.8, 1.0, length(n)) * 0.55);
}
vec3 ramp(vec3 c[4], float v){
  vec3 m = mix(c[0], c[1], smoothstep(0.0, 0.26, v));
  m = mix(m, c[2], smoothstep(0.16, 0.62, v));
  return mix(m, c[3], smoothstep(0.52, 1.08, v));
}
struct Metal { float sum, edge, lift; vec2 way; };
void pour(inout Metal m, float s, vec2 way, float edge, float lift, float k){
  float w = exp(-clamp(s / k, -40.0, 40.0));
  m.sum += w; m.way += w * way; m.edge += w * edge; m.lift += w * lift;
}
vec4 shine(Metal m, vec2 p, float k, vec3 c[4], float glow){
  if (m.sum <= 0.0) return vec4(0.0);
  float d = -k * log(m.sum), edge = max(m.edge / m.sum, 1.0), lift = m.lift / m.sum;
  vec2 g = normalize(m.way / m.sum + 1e-5);
  float n = pow(1.0 - clamp(-d / (edge * 0.985), 0.0, 1.0), 1.22);
  vec2 tilt = vec2(g.x, -g.y) * n;
  tilt += (1.0 - n) * (1.0 - lift) * 0.11 * vec2(sin(p.y * 0.05 + light * 4.0) + sin(p.x * 0.031), cos(p.x * 0.043 + light * 3.0) + sin((p.x + p.y) * 0.027));
  tilt *= min(1.0, 0.9999 / max(length(tilt), 1e-4));
  vec2 where = (p - 0.5 * size) / max(size.x, size.y) * 1.6; where.y = -where.y;
  float v = mix(room(tilt, where), 0.9 + 0.13 * tilt.y + 0.05 * sin(where.x * 4.0 + light * 1.3), smoothstep(0.93, 0.62, n) * lift);
  // A thread is too thin to mirror a room: it only has a bright and a dark side.
  v = mix(0.42 - 0.34 * tilt.x + 0.5 * tilt.y, v, smoothstep(2.0, 6.0, edge));
  float edgeOf = 0.75 / scale + 0.35, a = smoothstep(edgeOf, -edgeOf, d);
  vec2 rim = min(p, size - p);   // the glow ends before the canvas does
  float halo = glow * exp(-max(d, 0.0) / 15.0) * smoothstep(0.0, 26.0, min(rim.x, rim.y));
  return vec4(ramp(c, v) * a + c[2] * halo * (1.0 - a), a + halo * (1.0 - a) * 0.6);
}
void main(){
  vec2 p = vec2(gl_FragCoord.x, size.y * scale - gl_FragCoord.y) / scale;
  Metal one = Metal(0.0, 0.0, 0.0, vec2(0.0)), two = one;
  float s = 1e5, edge = 0.0, lift = 0.0; vec2 way = vec2(0.0); bool isGold = false;
  for (int i = 0; i <= many; i++) {
    bool ends = i == many;
    if (ends || of[i].z < 1.5) {   // the path before is whole: it flows into its metal
      if (i > 0) { if (isGold) pour(two, s, way, edge, lift, soft.y); else pour(one, s, way, edge, lift, soft.x); }
      if (ends) break;
      s = 1e5; isGold = of[i].z > 0.5;
    }
    vec2 ab = at[i].zw - at[i].xy, q = p - at[i].xy;
    float h = clamp(dot(q, ab) / max(dot(ab, ab), 1e-4), 0.0, 1.0), r = mix(of[i].x, of[i].y, h);
    vec2 v = q - ab * h; float l = length(v);
    if (l - r < s) { s = l - r; way = v / max(l, 1e-3); edge = r; lift = of[i].w; }
  }
  vec4 below = shine(one, p, soft.x, silver, 0.0), above = shine(two, p, soft.y, gold, 0.3);
  colour = above + below * (1.0 - above.a);
}`;

type Colour = [number, number, number];
const mixed = (a: Colour, b: Colour, k: number): Colour => [0, 1, 2].map((i) => a[i]! + (b[i]! - a[i]!) * k) as Colour;
const bright = ([r, g, b]: Colour) => 0.2126 * r + 0.7152 * g + 0.0722 * b;

/** Puts the paths into the two lists the shader reads. Gives how many places they take. */
export function pack(shapes: readonly Pick<Shape, "path" | "gold" | "lift">[], at: Float32Array, of: Float32Array): number {
  let n = 0;
  for (const { path, gold = false, lift = 0 } of shapes) {
    const parts = Math.max(path.length - 1, 1);
    if (!path.length || n + parts > at.length / 4 || path.every(([, , r]) => r < 0.15)) continue;
    for (let i = 0; i < parts; i++, n++) {
      const a = path[i]!, b = path[i + 1] ?? a;
      at.set([a[0], a[1], b[0], b[1]], n * 4);
      of.set([a[2], b[2], (gold ? 1 : 0) + (i ? 2 : 0), lift], n * 4);
    }
  }
  return n;
}

/** The colours of the theme, from dark to bright, so that metal stays metal in both. Silver takes only
 *  those without a hue: gold is what belongs to the person, and nothing else may look like it. */
function colours(canvas: HTMLCanvasElement): { silver: Colour[]; gold: Colour[] } {
  const look = getComputedStyle(canvas), pen = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
  const read = (name: string): Colour => {
    if (!pen) return [0.5, 0.5, 0.5];
    pen.fillStyle = look.getPropertyValue(name).trim();
    pen.fillRect(0, 0, 1, 1);
    const [r = 0, g = 0, b = 0] = pen.getImageData(0, 0, 1, 1).data;
    return [r / 255, g / 255, b / 255];
  };
  const black: Colour = [0, 0, 0], white: Colour = [1, 1, 1], yours = read("--c-yours");
  const silver = ["--c-land", "--c-hatch", "--c-ink-2", "--c-ink"].map(read).sort((a, b) => bright(a) - bright(b));
  return {
    silver: [silver[0]!, mixed(silver[1]!, black, 0.1), mixed(silver[2]!, black, 0.18), mixed(silver[3]!, white, 0.6)],
    gold: [mixed(yours, black, 0.93), mixed(yours, black, 0.44), yours, mixed(yours, white, 0.82)],
  };
}

export class Metal {
  private at = new Float32Array(MOST * 4);
  private of = new Float32Array(MOST * 4);
  private where: Record<string, WebGLUniformLocation | null> = {};
  private scale = 1;
  private constructor(private canvas: HTMLCanvasElement, private gl: WebGL2RenderingContext, private program: WebGLProgram) {
    for (const name of ["size", "scale", "light", "many", "at", "of", "soft", "silver", "gold"]) this.where[name] = gl.getUniformLocation(program, name);
    this.dye();
  }

  /** null: this device cannot. The caller then draws plain round shapes. */
  static on(canvas: HTMLCanvasElement): Metal | null {
    const gl = canvas.getContext("webgl2", { alpha: true, premultipliedAlpha: true, antialias: false });
    if (!gl || gl.isContextLost()) return null;
    const program = gl.createProgram();
    for (const [kind, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]] as const) {
      const shader = gl.createShader(kind);
      if (!shader) return null;
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      gl.attachShader(program, shader);
      gl.deleteShader(shader);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
      console.warn("The metal could not be drawn:", gl.getProgramInfoLog(program));
      return null;
    }
    gl.useProgram(program);
    return new Metal(canvas, gl, program);
  }

  dye() {
    const { silver, gold } = colours(this.canvas);
    this.gl.uniform3fv(this.where.silver!, silver.flat());
    this.gl.uniform3fv(this.where.gold!, gold.flat());
  }

  fit(width: number, height: number) {
    this.scale = 2;   // also on a coarse screen: the light in the metal is finer than its pixels
    this.canvas.width = Math.round(width * this.scale);
    this.canvas.height = Math.round(height * this.scale);
    this.gl.viewport(0, 0, this.canvas.width, this.canvas.height);
    this.gl.uniform2f(this.where.size!, width, height);
    this.gl.uniform1f(this.where.scale!, this.scale);
  }

  draw(shapes: readonly Shape[], light: number, soft: readonly [number, number]) {
    const { gl, where } = this;
    gl.uniform1i(where.many!, pack(shapes, this.at, this.of));
    gl.uniform4fv(where.at!, this.at);
    gl.uniform4fv(where.of!, this.of);
    gl.uniform2f(where.soft!, ...soft);
    gl.uniform1f(where.light!, light);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }

  end() {
    this.gl.deleteProgram(this.program);
    // A page holds only a few of these. Leaving gives the place back; a second start of the same page keeps it.
    setTimeout(() => { if (!this.canvas.isConnected) this.gl.getExtension("WEBGL_lose_context")?.loseContext(); });
  }
}
