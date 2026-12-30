// How any land of the app is looked at: one lens, one way to turn, one way to fit into its place.
// Nothing here touches the screen, so that the way in can work out where the land of a page will
// stand before that page has drawn it.
import type { PerspectiveCamera } from "three";

export type Point3 = readonly [number, number, number];
export interface Size { width: number; height: number }
/** The room that the words need beside a land, in pixels. */
export interface Room { left: number; right: number; top: number; under: number }
export interface Seen { turn: number; tilt: number }
/** How far away the eye stands, and how far up or down it looks. */
export interface Stand { far: number; up: number }

/** The size of a land in the scene. Its height is a third of its width at most. */
export const WIDE = 12, DEEP = 8.4, TALL = 3.5, UNDER = 0.55;
export const FOV = 18, RAD = Math.PI / 180;
export const LOWEST = 14, HIGHEST = 89.5;

/** How far away all the points just fit, and how far to look up or down for them to stand in the
 *  middle. The points themselves count, not a box around them. */
export function fit(points: readonly Point3[], { turn, tilt }: Seen, size: Size, room: Room): Stand {
  const a = turn * RAD, b = tilt * RAD, half = Math.tan((FOV / 2) * RAD);
  const wide = half * (size.width / size.height) * (1 - (room.left + room.right) / size.width), high = half * (1 - (room.top + room.under) / size.height);
  const seen = points.map(([x, y, z]) => {
    const near = x * Math.sin(a) + z * Math.cos(a);
    return { x: x * Math.cos(a) - z * Math.sin(a), y: y * Math.cos(b) - near * Math.sin(b), z: y * Math.sin(b) + near * Math.cos(b) };
  });
  let far = 40, up = 0;
  for (let k = 0; k < 8; k++) {
    let top = -Infinity, low = Infinity, reach = 0;
    for (const p of seen) { const y = (p.y - up) / (far - p.z); top = Math.max(top, y); low = Math.min(low, y); }
    up += ((top + low) / 2) * far;
    for (const p of seen) reach = Math.max(reach, p.z + Math.max(Math.abs(p.x) / wide, Math.abs(p.y - up) / high));
    far = reach;
  }
  return { far, up: up + ((room.top - room.under) / size.height) * half * far };
}

/** Puts the eye there. */
export function stand(camera: PerspectiveCamera, { turn, tilt }: Seen, { far, up }: Stand): void {
  const a = turn * RAD, b = tilt * RAD;
  camera.up.set(-Math.sin(a) * Math.sin(b), Math.cos(b), -Math.cos(a) * Math.sin(b));
  camera.position.set(Math.sin(a) * Math.cos(b) * far, Math.sin(b) * far, Math.cos(a) * Math.cos(b) * far).addScaledVector(camera.up, up);
  camera.lookAt(camera.up.clone().multiplyScalar(up));
  camera.updateMatrixWorld();
}

/** The lens for a place on the screen. `within`: the picture is larger than the place, which lies at
 *  x and y in it. That is how a land flies over a whole page to its place. */
export function lens(camera: PerspectiveCamera, size: Size, room: Pick<Room, "left" | "right">, within?: Size & { x: number; y: number }): void {
  camera.aspect = size.width / size.height;
  camera.setViewOffset(size.width, size.height, (room.right - room.left) / 2 - (within?.x ?? 0), -(within?.y ?? 0), within?.width ?? size.width, within?.height ?? size.height);
  camera.updateProjectionMatrix();
}

/** One curve for all of the app: quick away, soft to rest. */
export const settle = (t: number) => 1 - (1 - Math.min(1, Math.max(0, t))) ** 3;

export const wantsStill = () => typeof matchMedia !== "undefined" && matchMedia("(prefers-reduced-motion: reduce)").matches;

let canDraw: boolean | undefined;
/** Asked once: a browser gives only some sixteen of these. */
export function hasWebGL(): boolean {
  if (canDraw === undefined) {
    try {
      const gl = document.createElement("canvas").getContext("webgl2");
      canDraw = !!gl;
      gl?.getExtension("WEBGL_lose_context")?.loseContext();
    } catch {
      canDraw = false;
    }
  }
  return canDraw;
}
