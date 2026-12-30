// The clock of a replay. It turns the time on the screen into the time of the run; what happened
// when is in the story and is never moved.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

export class Play {
  runs = false;
  private base = 0;
  private since = 0;
  constructor(readonly long: number, public speed: number) {}

  at(now: number): number {
    return Math.min(this.long, this.base + (this.runs ? (now - this.since) * this.speed : 0));
  }
  isOver(now: number): boolean { return this.at(now) >= this.long; }
  go(now: number): void {
    if (this.isOver(now)) this.base = 0;
    else this.base = this.at(now);
    this.since = now;
    this.runs = true;
  }
  stop(now: number): void {
    this.base = this.at(now);
    this.runs = false;
  }
  pace(speed: number, now: number): void {
    this.base = this.at(now);
    this.since = now;
    this.speed = speed;
  }
  seek(to: number, now: number): void {
    this.base = Math.min(this.long, Math.max(0, to));
    this.since = now;
  }
}

/** A run of this length is well seen in about this many ms. */
const WELL_SEEN = 16_000, TOO_SHORT = 100;

/** Its true speed, one at which it is well seen, and one twice as quick. Slow ones for quick code. */
export function speedsFor(long: number): number[] {
  if (long < TOO_SHORT) return [];
  let quick = 1;
  while (long / quick > WELL_SEEN) quick *= 2;
  while (long / quick < WELL_SEEN / 2 && quick > 1 / 16) quick /= 2;
  const all = quick > 1 ? [1, quick, quick * 2] : quick < 1 ? [quick, quick * 2, 1] : [1, 2];
  return [...new Set(all)].sort((a, b) => a - b);
}
/** The one a replay begins with: at which it is well seen. */
export const usualSpeed = (long: number): number => {
  const all = speedsFor(long);
  return all.find((s) => long / s <= WELL_SEEN) ?? 1;
};
export const speedName = (s: number) => (s === 1 ? "True speed" : s > 1 ? `${s} times faster` : `${Math.round(1 / s)} times slower`);

export function clockText(at: number, long: number): string {
  if (long < 3000) return `${(at / 1000).toFixed(2)} s`;
  const all = Math.floor(at / 1000);
  return `${Math.floor(all / 60)}:${String(all % 60).padStart(2, "0")}`;
}

export interface Playing {
  /** The moment that is shown: the last one of `moments` that has passed. */
  moment: number;
  /** The exact time, for whoever draws every picture. */
  time: () => number;
  runs: boolean;
  over: boolean;
  speed: number;
  /** Grows with every jump, so that whoever draws does not fly there. */
  jumps: number;
  toggle: () => void;
  seek: (to: number) => void;
  pace: (speed: number) => void;
}

/** Plays `moments`. A page that nobody sees does not play on. */
export function usePlay(moments: readonly number[], long: number, auto: boolean): Playing {
  // A run that is over stands at its end until somebody plays it.
  const play = useMemo(() => { const p = new Play(long, usualSpeed(long)); p.seek(long, 0); return p; }, [long]);
  const [shown, setShown] = useState({ moment: auto ? 0 : long, runs: false, over: !auto, speed: play.speed, jumps: 0 });
  const kept = useRef(moments);
  kept.current = moments;

  const look = useCallback((more: Partial<typeof shown> = {}) => {
    const now = performance.now(), at = play.at(now);
    let moment = 0;
    for (const m of kept.current) if (m <= at) moment = m; else break;
    const over = at >= long;
    // Stopped, not only marked as such: its place in the time is the end.
    if (over) play.stop(now);
    setShown((now) => {
      const next = { ...now, moment, over, runs: play.runs, speed: play.speed, ...more };
      return next.moment === now.moment && next.over === now.over && next.runs === now.runs && next.speed === now.speed && next.jumps === now.jumps ? now : next;
    });
  }, [play, long]);

  useEffect(() => {
    if (auto) play.go(performance.now());
    look();
  }, [play, auto, look]);
  useEffect(() => {
    if (!shown.runs) return;
    let frame = requestAnimationFrame(function step() { look(); frame = requestAnimationFrame(step); });
    return () => cancelAnimationFrame(frame);
  }, [shown.runs, look]);
  useEffect(() => {
    let was = false;
    const seen = () => {
      const now = performance.now();
      if (document.hidden) { was = play.runs; if (was) play.stop(now); } else if (was) play.go(now);
      look();
    };
    document.addEventListener("visibilitychange", seen);
    return () => document.removeEventListener("visibilitychange", seen);
  }, [play, look]);

  const jumped = () => look({ jumps: shown.jumps + 1 });
  return {
    ...shown,
    time: useCallback(() => play.at(performance.now()), [play]),
    toggle: () => {
      const now = performance.now(), again = play.isOver(now);
      if (play.runs) play.stop(now); else play.go(now);
      if (again) jumped(); else look();
    },
    seek: (to) => { play.seek(to, performance.now()); jumped(); },
    pace: (speed) => { play.pace(speed, performance.now()); look(); },
  };
}
