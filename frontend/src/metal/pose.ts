// The Core: one drop of quicksilver. Each true state of a run is a shape made of the same eight
// drops, so that every state flows into the next. The eighth is gold: your yes.
import type { Metal } from "./smith";

export const STATES = ["rests", "thinks", "reaches", "checks", "waits", "done", "refused"] as const;
export type CoreState = (typeof STATES)[number];

/** What a state means, in words: for a screen reader and for whoever asks. */
export const MEANS: Record<CoreState, string> = {
  rests: "Nothing is being worked on",
  thinks: "A model is thinking",
  reaches: "Something is being fetched or worked out",
  checks: "The figures are being checked",
  waits: "It waits for your yes",
  done: "Done",
  refused: "It ended without an answer",
};

const DROPS = 8, EACH = 6, TAU = Math.PI * 2;
/** x, y, half width, half height, corner, hole for each drop, in units of the Core's radius. */
export type Pose = Float32Array;
export const newPose = (): Pose => new Float32Array(DROPS * EACH);

const put = (p: Pose, n: number, x: number, y: number, w: number, h = w, corner = Math.min(w, h), hole = 0) => p.set([x, y, w, h, corner, hole], n * EACH);

/** The shape of a state at second `t`. `toward`: the direction it reaches in, in turns of the circle. */
export function poseOf(state: CoreState, t: number, p: Pose, toward = 0): Pose {
  p.fill(0);
  if (state === "thinks") {
    put(p, 0, 0, 0, 0.74);
    for (let i = 0; i < 5; i++) {
      const a = t * (0.9 + 0.13 * i) * (i % 2 ? -1 : 1) + (i * TAU) / 5, far = 0.42 + 0.17 * Math.sin(t * 1.7 + i * 2.1);
      put(p, i + 1, Math.cos(a) * far, Math.sin(a) * far, 0.50 + 0.08 * Math.sin(t * 2.3 + i));
    }
  } else if (state === "reaches") {
    const a = toward * TAU, beat = (t * 0.62) % 1, out = beat < 0.5 ? ease(beat * 2) : 1 - ease(beat * 2 - 1);
    put(p, 0, -Math.cos(a) * 0.26 * out, -Math.sin(a) * 0.26 * out, 0.88 - 0.10 * out);
    for (let i = 0; i < 4; i++) {
      const far = 0.12 + out * (0.28 + i * 0.23);
      put(p, i + 1, Math.cos(a) * far, Math.sin(a) * far, 0.56 - i * 0.115);
    }
  } else if (state === "checks") {
    const k = 0.5 - 0.5 * Math.cos(t * 1.9);
    put(p, 0, -0.74 * k, 0, 0.92 - 0.30 * k);
    put(p, 1, 0.74 * k, 0, 0.92 - 0.30 * k);
  } else if (state === "waits") {
    put(p, 0, 0, 0, 0.98, 0.98, 0.98, 0.60);
    put(p, 7, 0, 0, 0.32 + 0.022 * Math.sin(t * 2));
  } else if (state === "done") {
    put(p, 0, 0, 0, 1.12, 0.60, 0.60);
  } else if (state === "refused") {
    put(p, 0, -0.40, 0.10, 0.52);
    put(p, 1, 0.46, -0.06, 0.40);
    put(p, 2, 0.06, 0.52, 0.20);
  } else {
    put(p, 0, 0, 0, 0.92 + 0.014 * Math.sin(t * 1.1), 0.92 + 0.014 * Math.sin(t * 1.1 + 1.6));
  }
  return p;
}

const ease = (k: number) => (k < 0.5 ? 4 * k * k * k : 1 - (-2 * k + 2) ** 3 / 2);

/** Moves what is shown a step nearer to what it should be. Says how far it still is. */
export function flow(shown: Pose, wanted: Pose, dt: number, speed = 9): number {
  const k = 1 - Math.exp(-dt * speed);
  let far = 0;
  for (let i = 0; i < shown.length; i++) {
    const step = wanted[i]! - shown[i]!;
    far = Math.max(far, Math.abs(step));
    shown[i] = shown[i]! + step * k;
  }
  return far;
}

export function pour(metal: Metal, p: Pose, x: number, y: number, r: number): void {
  for (let i = 0; i < DROPS; i++) {
    const [dx, dy, w, h, corner, hole] = p.subarray(i * EACH, i * EACH + EACH) as unknown as [number, number, number, number, number, number];
    if (w * r > 0.4) metal.add(x + dx * r, y + dy * r, w * r, { h: h * r, corner: Math.min(corner, w, h) * r, hole: hole > 0.06 ? hole * r : 0, gold: i === 7 });
  }
}
