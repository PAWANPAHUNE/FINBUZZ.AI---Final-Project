// The relief in the measures of the scene. Without three.js, so that also the way in may read it.
import { DEEP, TALL, UNDER, WIDE, type Point3, type Room, type Seen, type Size } from "../land/view";
import type { Land } from "./field";

export const SIDE: Seen = { turn: -31, tilt: 33 }, ABOVE: Seen = { turn: 0, tilt: 89.5 };

export interface Form {
  /** What one of the figures is in the scene. */
  scale: number;
  /** The figure at the underside. */
  floor: number;
  middle: number;
  /** The places that can touch the edge of the picture, and the corners of the floor. */
  points: Point3[];
}

export function formOf(land: Land): Form {
  const scale = TALL / (land.high - land.low || 1), floor = land.low - UNDER / scale, middle = (land.low + land.high) / 2;
  const points: Point3[] = [], lastU = land.sectors - 1, lastV = land.weeks - 1;
  for (let i = 0; i <= lastU; i++) for (let j = 0; j <= lastV; j++) {
    const x = (i / lastU - 0.5) * WIDE, z = (j / lastV - 0.5) * DEEP, v = land.at(i, j), rimU = i === 0 || i === lastU, rimV = j === 0 || j === lastV;
    if (!Number.isNaN(v) && (rimU || rimV || v > middle)) points.push([x, (v - middle) * scale, z]);
    if (rimU && rimV) points.push([x, (floor - middle) * scale, z]);
  }
  return { scale, floor, middle, points };
}

/** On a phone the scale at its left needs more room than the names at its right. */
export const roomOf = ({ width }: Size): Room => (width < 560 ? { left: 70, right: 36, top: 32, under: 28 } : { left: 88, right: 88, top: 38, under: 32 });

/** How far a week has grown when the front of the building has come to `front`, from 0 to 1. The
 *  same sum as in the shader. */
export const GROWS_OVER = 3;
export const grownAt = (front: number, week: number): number => 1 - (1 - Math.min(1, Math.max(0, (front - week) / GROWS_OVER))) ** 3;
