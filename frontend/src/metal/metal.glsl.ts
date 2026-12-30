export const MOST = 48;

export const VERTEX = `#version 300 es
void main(){ vec2 v = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2); gl_Position = vec4(v * 2.0 - 1.0, 0.0, 1.0); }`;

/** Liquid metal as a height above the page: a soft union of round shapes, whose height follows from
 *  the distance to its rim. What it mirrors is one real small room: a white soft light above, a blue
 *  window at the left, a tall warm light at the right, the dark table below. */
export const FRAGMENT = `#version 300 es
precision highp float;
uniform vec2 size, origin, screen, soft;
uniform float scale, time, mood, dull, shadow;
uniform vec3 light;          // how far the lights have glided, and where the hand is
uniform int many;
uniform vec4 at[${MOST}];    // x, y, half width, half height
uniform vec4 of[${MOST}];    // corner, hole, gold, lift
out vec4 colour;

float hash(vec2 p){ return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float pane(vec2 p, vec2 h, float s){ vec2 d = abs(p) - h; return 1.0 - smoothstep(-s, s, max(d.x, d.y)); }
mat2 turn(float a){ float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }
float lum(vec3 c){ return dot(c, vec3(0.30, 0.55, 0.15)); }

vec3 room(vec2 n, vec2 where){
  float nz = sqrt(max(1.0 - dot(n, n), 0.0));
  vec3 r = vec3(2.0 * nz * n, 2.0 * nz * nz - 1.0);
  vec3 o = vec3(where.x * 1.5, where.y * 0.9, 0.0);
  float g = light.x;
  float warm = 0.5 + 0.5 * mood;
  vec3 KEY = vec3(1.13, 1.19, 1.25);
  vec3 BLUE = mix(vec3(0.62, 0.70, 0.82), vec3(0.76, 0.75, 0.74), warm);
  vec3 WARM = vec3(1.42, 0.74, 0.20) * mix(0.75, 1.0, warm);
  vec3 v = vec3(0.016, 0.017, 0.019);
  if (r.y > 0.02) {
    float t = (1.35 - o.y) / r.y; vec2 h = o.xz + t * r.xz - vec2(-0.30 + 0.45 * sin(g) + light.y * 0.9, 0.55 - light.z * 0.5);
    h = turn(0.30) * h; float s = 0.05 + 0.05 * t;
    v += KEY * (pane(h - vec2(-0.66, 0.0), vec2(0.60, 0.62), s) + 0.82 * pane(h - vec2(0.66, 0.0), vec2(0.60, 0.62), s)) / (1.0 + 0.10 * t * t);
  }
  if (r.x > 0.02) {
    float t = (2.1 - o.x) / r.x; vec2 h = o.yz + t * r.yz - vec2(0.15 + light.z * 0.4, 0.30 + 0.25 * cos(g * 0.8));
    v += WARM * 0.95 * pane(h, vec2(1.25, 0.24), 0.06 + 0.03 * t) / (1.0 + 0.05 * t * t);
  }
  if (r.x < -0.02) {
    float t = (-2.0 - o.x) / r.x; vec2 h = o.yz + t * r.yz - vec2(0.1 + light.z * 0.4, 0.25 + 0.12 * sin(g * 0.7));
    v += BLUE * 1.05 * pane(h, vec2(1.05, 0.62), 0.22) / (1.0 + 0.05 * t * t);
  }
  if (r.z > 0.0) {
    vec2 h = o.xy + (2.4 - o.z) / max(r.z, 0.05) * r.xy;
    v += vec3(0.30, 0.31, 0.33) * exp(-dot(h - vec2(-0.5, 0.9), h - vec2(-0.5, 0.9)) * 0.30);
  }
  if (r.y < 0.0) {
    float t = (-0.75 - o.y) / min(r.y, -0.02); vec2 h = o.xz + t * r.xz;
    v += mix(vec3(0.24, 0.25, 0.27), vec3(0.50, 0.33, 0.16), 0.5 + 0.5 * clamp(h.x * 0.6, -1.0, 1.0)) * exp(-0.16 * dot(h - vec2(-0.2, 0.4), h - vec2(-0.2, 0.4)));
  }
  float rim = smoothstep(0.80, 1.0, length(n));
  vec3 edge = mix(vec3(0.24, 0.25, 0.28), vec3(0.95, 0.94, 0.91), smoothstep(-0.7, 0.9, n.y + 0.3 * n.x));
  return mix(v, edge, rim * 0.52);
}
vec3 silver(vec3 l){
  float v = lum(l);
  vec3 tint = mix(vec3(1.0), l / max(v, 1e-3), 0.55);
  float c = mix(0.026, 0.352, smoothstep(0.0, 0.26, v));
  c = mix(c, 0.720, smoothstep(0.16, 0.62, v));
  c = mix(c, 0.992, smoothstep(0.52, 1.08, v));
  return min(c * mix(tint, vec3(1.0), smoothstep(0.65, 1.1, v)), vec3(1.0));
}
vec3 gold(vec3 l){
  float v = lum(l);
  vec3 c = mix(vec3(0.300, 0.105, 0.006), vec3(0.930, 0.420, 0.040), smoothstep(0.0, 0.25, v));
  c = mix(c, vec3(1.000, 0.680, 0.130), smoothstep(0.17, 0.60, v));
  return mix(c, vec3(1.0, 0.925, 0.690), smoothstep(0.55, 1.10, v));
}
void field(vec2 p, float group, float k, out float d, out vec2 g, out float edge, out float lift){
  float sum = 0.0; g = vec2(0.0); edge = 0.0; lift = 0.0;
  for (int i = 0; i < many; i++) {
    if (abs(of[i].z - group) > 0.5) continue;
    vec2 q = p - at[i].xy; float r = of[i].x;
    vec2 e = abs(q) - at[i].zw + r; vec2 m = max(e, 0.0); float l = length(m);
    float s = l + min(max(e.x, e.y), 0.0) - r;
    if (s > max(90.0, 9.0 * k)) continue;
    vec2 dir = l > 1e-3 ? sign(q) * m / l : (e.x > e.y ? vec2(sign(q.x), 0.0) : vec2(0.0, sign(q.y)));
    float wide = min(min(at[i].z, at[i].w), r);
    if (of[i].y > 0.0) { float lq = length(q); float t = of[i].y - lq; if (t > s) { s = t; dir = -q / max(lq, 1e-3); } wide = 0.5 * (at[i].z - of[i].y); }
    float w = exp(-clamp(s / k, -40.0, 40.0));
    sum += w; g += w * dir; edge += w * wide; lift += w * of[i].w;
  }
  d = sum > 0.0 ? -k * log(sum) : 1e5;
  g /= max(sum, 1e-20); edge /= max(sum, 1e-20); lift /= max(sum, 1e-20);
}
vec3 metal(vec2 p, float d, vec2 g, float edge, float lift, float group){
  float u = clamp(-d / max(edge * 0.985, 1.0), 0.0, 1.0);
  float n = pow(1.0 - u, 1.22);
  vec2 dir = normalize(g + 1e-5);
  vec2 tilt = dir * n; tilt.y = -tilt.y;
  float slow = light.x * 4.0;
  tilt += (1.0 - n) * (1.0 - lift) * 0.055 * vec2(sin(p.y * 0.050 + slow) + sin(p.x * 0.031 - slow * 0.7), cos(p.x * 0.043 + slow * 0.8) + sin((p.x + p.y) * 0.027 + slow));
  tilt *= min(1.0, 0.9999 / max(length(tilt), 1e-4));
  vec2 where = (p + origin - 0.5 * screen) / screen.y; where.y = -where.y;
  vec3 v = room(tilt, where);
  float top = smoothstep(0.93, 0.62, n) * lift;
  v = mix(v, vec3(0.88 + 0.13 * tilt.y + 0.06 * sin(where.x * 5.0 + light.x * 1.3 + light.y * 3.0)), top);
  vec3 c = group < 0.5 ? silver(v) : gold(v);
  return mix(c, vec3(lum(c)) * vec3(0.20, 0.23, 0.29), dull);
}
void main(){
  vec2 p = vec2(gl_FragCoord.x, size.y * scale - gl_FragCoord.y) / scale;
  float d, edge, lift, dg, eg, lg; vec2 g, gg;
  field(p, 0.0, soft.x, d, g, edge, lift);
  field(p, 1.0, soft.y, dg, gg, eg, lg);
  float near = min(d, dg); vec2 gn = d < dg ? g : gg;
  // premultiplied: first the shadow, then the light that the metal throws under itself. Both are
  // gone well before the edge of the canvas, or a square would stand in the room
  vec2 e = min(p, size - p); float edgeOf = min(e.x, e.y);
  float air = smoothstep(1.0, min(24.0, 0.2 * min(size.x, size.y)), edgeOf);
  float a = shadow * air * (0.50 * exp(-max(near, 0.0) / 6.0) * (0.22 + 0.78 * max(gn.y, 0.0)) + 0.16 * exp(-max(near, 0.0) / 13.0) * (0.35 + 0.65 * max(gn.y, 0.0)));
  vec3 col = vec3(0.0) * a;
  float under = shadow * air * max(gg.y, 0.0) * exp(-max(dg, 0.0) / 12.0) * step(0.0, dg) * 0.42;
  col = col * (1.0 - under) + vec3(1.00, 0.52, 0.10) * under; a = a * (1.0 - under) + under;
  under = shadow * air * max(g.y, 0.0) * exp(-max(d, 0.0) / 11.0) * step(0.0, d) * 0.20 * (1.0 - dull);
  col = col * (1.0 - under) + vec3(0.80, 0.81, 0.83) * under; a = a * (1.0 - under) + under;
  float aa = 0.75 / scale + 0.35;
  float k = smoothstep(aa, -aa, dg);
  if (k > 0.0) { col = mix(col, metal(p, dg, gg, eg, lg, 1.0), k); a = mix(a, 1.0, k); }
  k = smoothstep(aa, -aa, d);
  if (k > 0.0) { col = mix(col, metal(p, d, g, edge, lift, 0.0), k); a = mix(a, 1.0, k); }
  col += (hash(gl_FragCoord.xy + fract(time) * 61.0) - 0.5) * 0.010 * a;
  // nothing may end in a hard line at the edge of its canvas
  float fade = smoothstep(0.0, 6.0, edgeOf);
  colour = vec4(col, a) * fade;
}`;
