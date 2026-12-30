import { wantsStill } from "../land/view";
import { lightMetal } from "./smith";

// The room behind every page: soft white light falls in from the upper left, an amber glow lies in the
// lower right corner, and the metal throws moving ripples of light into both. It is soft, so half
// the size is enough, thirty times a second. Without React: the sign-in page stands in it too.
const EVERY = 2, SMALLER = 0.5;
const FRAGMENT = `#version 300 es
precision highp float;
uniform vec2 size; uniform float time, mood; out vec4 colour;
float hash(vec2 p){ return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
mat2 turn(float a){ float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }
float ripple(vec2 p, float t){
  vec2 q = mod(p, 6.28318) - 250.0, i = q; float c = 1.0;
  for (int n = 0; n < 4; n++) {
    float a = t * (1.0 - 0.28 * float(n + 1));
    i = q + vec2(cos(a - i.x) + sin(a + i.y), sin(a - i.y) + cos(a + i.x));
    c += 1.0 / length(vec2(q.x / (sin(i.x + a) / 0.005), q.y / (cos(i.y + a) / 0.005)));
  }
  c = 1.17 - pow(c / 4.0, 1.4);
  return pow(abs(c), 8.0);
}
void main(){
  vec2 uv = gl_FragCoord.xy / size; float wide = size.x / size.y;
  vec2 p = (uv - 0.5) * vec2(wide, 1.0);
  float warm = 0.5 + 0.5 * mood;
  vec3 BLUE = mix(vec3(0.150, 0.165, 0.190), vec3(0.190, 0.182, 0.170), warm);
  vec3 WARM = mix(vec3(0.200, 0.110, 0.050), vec3(0.430, 0.200, 0.035), warm);
  vec3 col = mix(vec3(0.034, 0.036, 0.040), vec3(0.070, 0.074, 0.081), smoothstep(0.0, 1.0, uv.y * 0.8 + (0.5 - uv.x) * 0.4));
  // the window: two tall panes of light lie slanting on the wall
  vec2 a = p - vec2(-0.5 * wide + 0.02, 0.62);
  float fall = exp(-dot(a * vec2(0.74, 0.98), a * vec2(0.74, 0.98)) * 1.0);
  vec2 w = turn(0.62) * a; w.x += 0.02 * sin(time * 0.13);
  float panes = smoothstep(0.30, 0.0, abs(w.x - 0.02) - 0.13) + 0.72 * smoothstep(0.26, 0.0, abs(w.x - 0.46) - 0.10);
  float blue = fall * (0.30 + 0.60 * panes);
  // the far corner: a low amber glow, stronger on a rising day
  vec2 b = p - vec2(0.5 * wide + 0.04, -0.60);
  float gold = exp(-dot(b * vec2(0.92, 1.25), b * vec2(0.92, 1.25)) * 1.7);
  float r1 = ripple(turn(0.5) * p * 4.2 + vec2(1.0, time * 0.02), time * 0.22 + 7.0);
  float r2 = ripple(turn(-0.4) * p * 5.0 + 3.0, time * 0.25 + 31.0);
  col += BLUE * blue * (0.86 + 0.75 * min(r1, 1.6));
  col += WARM * gold * (0.62 + 0.80 * min(r2, 1.6));
  col *= 1.0 - 0.42 * smoothstep(0.55, 1.25, length(p * vec2(0.62, 1.0)));
  col += (hash(gl_FragCoord.xy + fract(time)) - 0.5) / 160.0;
  colour = vec4(col, 1.0);
}`;

let wanted = 0;
let changed: (() => void) | undefined;
/** -1 a falling day, 0, 1 a rising one. */
export function setMood(mood: number): void {
  wanted = Math.max(-1, Math.min(1, mood));
  changed?.();
}

/** Lights the room on this canvas. What it gives back puts the light out. */
export function lightRoom(el: HTMLCanvasElement): () => void {
  const gl = typeof WebGL2RenderingContext === "undefined" ? null : el.getContext("webgl2", { alpha: false, antialias: false });
  if (!gl) return () => undefined;
  const program = gl.createProgram()!;
  for (const [kind, text] of [[gl.VERTEX_SHADER, "#version 300 es\nvoid main(){ vec2 v = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2); gl_Position = vec4(v * 2.0 - 1.0, 0.0, 1.0); }"], [gl.FRAGMENT_SHADER, FRAGMENT]] as const) {
    const shader = gl.createShader(kind)!;
    gl.shaderSource(shader, text);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  gl.useProgram(program);
  const at = (name: string) => gl.getUniformLocation(program, name);
  const size = at("size"), time = at("time"), light = at("mood");
  let frame = 0, count = 0, mood = wanted;
  const draw = (now: number) => {
    gl.uniform1f(time, now / 1000 + 40);
    gl.uniform1f(light, mood);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  };
  const fit = () => {
    el.width = Math.round(innerWidth * SMALLER);
    el.height = Math.round(innerHeight * SMALLER);
    gl.viewport(0, 0, el.width, el.height);
    gl.uniform2f(size, el.width, el.height);
    draw(wantsStill() ? 0 : performance.now());
  };
  const step = (now: number) => {
    frame = 0;
    if (document.hidden || gl.isContextLost()) return;
    if (count++ % EVERY === 0) {
      const more = wanted - mood;
      if (Math.abs(more) > 0.004) { mood += more * 0.035; lightMetal(mood); }
      draw(now);
    }
    frame = requestAnimationFrame(step);
  };
  const go = () => {
    if (wantsStill()) { mood = wanted; lightMetal(mood); draw(0); } else if (!frame) frame = requestAnimationFrame(step);
  };
  changed = go;
  fit();
  go();
  addEventListener("resize", fit);
  document.addEventListener("visibilitychange", go);
  return () => {
    cancelAnimationFrame(frame);
    changed = undefined;
    removeEventListener("resize", fit);
    document.removeEventListener("visibilitychange", go);
  };
}
