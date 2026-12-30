import { useEffect, useRef } from "react";
import css from "./face.module.css";

/* The shares fall once through the rules. Each has its fate from the server before it starts; how it
   falls there is a pure function of the time, so a picture without movement is the same one at its end. */

const PULL = 2600, SLOWED = 0.34, APART = 9, R = 6.5, DEEP = 0.115;

interface Disc { x: number; y: number; w: number; h: number }
interface Drop { path: number[]; times: number[]; speeds: number[]; from: number; to: number; at: number; end: number; size: number; owned: boolean; deep: number; fate: number }

/** 0..1, always the same for the same number: nothing here is left to chance. */
const mixed = (n: number, salt: number) => { const v = Math.sin(n * 127.1 + salt * 311.7) * 43758.5453; return v - Math.floor(v); };

/** `n` places on a disc, spread evenly. */
const place = (i: number, n: number) => {
  const r = Math.sqrt((i + 0.5) / n) * 0.9, a = i * 2.39996;
  return { u: r * Math.cos(a), v: r * Math.sin(a) };
};

export function Fall({ fates, owned, still, mark }: { fates: number[]; owned: boolean[]; still: boolean; mark: string }) {
  const at = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = at.current!, room = canvas.parentElement!, ink = canvas.getContext("2d");
    if (!ink) return;
    const style = getComputedStyle(canvas), color = (name: string) => style.getPropertyValue(name).trim();
    const amber = color("--c-press"), light = color("--c-ink"), shade = color("--c-metal-shade"), dull = color("--c-line-2");
    let discs: Disc[] = [], drops: Drop[] = [], frame = 0, begun = 0, last = 0, wide = 0, high = 0;

    const measure = () => {
      const all = canvas.getBoundingClientRect(), box = (el: Element) => { const b = el.getBoundingClientRect(); return { x: b.left - all.left + b.width / 2, y: b.top - all.top, w: b.width, b: b.height }; };
      const dpr = Math.min(devicePixelRatio || 1, 2);
      [wide, high] = [all.width, all.height];
      if (canvas.width !== Math.round(wide * dpr) || canvas.height !== Math.round(high * dpr)) { canvas.width = Math.round(wide * dpr); canvas.height = Math.round(high * dpr); }
      ink.setTransform(dpr, 0, 0, dpr, 0, 0);
      discs = [...room.querySelectorAll("[data-mesh]")].map((el) => { const b = box(el), h = Math.min(b.w * DEEP, b.b * 0.62); return { x: b.x, y: b.y + b.b - h / 2, w: b.w, h }; });
      const slots = [...room.querySelectorAll("[data-slot]")].map((el) => { const b = box(el); return { x: b.x, y: b.y + b.b / 2, size: b.w / 2 }; });
      const many = discs.map((_, k) => fates.filter((f) => f === k).length), used = discs.map(() => 0);
      let through = 0;
      last = 0;
      drops = fates.flatMap((fate, i) => {
        const at = (mixed(i, 1) * fates.length * APART) / 1000, mouth = discs[0];
        if (!mouth) return [];
        const disc = discs[fate], from = mouth.x + (mixed(i, 2) + mixed(i, 3) - 1) * mouth.w * 0.3;
        let to = { x: 0, y: 0, size: R }, deep = 0, mine = false;
        if (fate >= 0) {
          if (!disc) return [];
          const p = place(used[fate]!++, many[fate]!);
          deep = p.v;
          to = { x: disc.x + (p.u * disc.w) / 2, y: disc.y + (p.v * disc.h) / 2 - R * 0.8, size: R * (1 + p.v * 0.12) };
        } else {
          const n = through++, slot = slots[Math.min(n, slots.length - 1)];
          if (!slot) return [];
          mine = !!owned[n];
          to = slot;
        }
        const path = [0, ...discs.slice(0, fate >= 0 ? fate : undefined).map((d) => d.y), to.y], times = [0], speeds = [0];
        for (let k = 1; k < path.length; k++) {
          const h = Math.max(1, path[k]! - path[k - 1]!), v = speeds[k - 1]!, t = (Math.sqrt(v * v + 2 * PULL * h) - v) / PULL;
          times.push(times[k - 1]! + t);
          speeds.push((v + PULL * t) * SLOWED);
        }
        const end = at + times.at(-1)!;
        last = Math.max(last, end + 0.5);
        return [{ path, times, speeds, from, to: to.x, at, end, size: to.size, owned: mine, deep, fate }];
      }).sort((a, b) => a.deep - b.deep);
    };

    const bead = (x: number, y: number, r: number, mine: boolean, rest: number) => {
      const g = ink.createRadialGradient(x - r * 0.35, y - r * 0.42, r * 0.08, x, y, r);
      if (mine) { g.addColorStop(0, "#fff3cf"); g.addColorStop(0.36, amber); g.addColorStop(1, shade); }
      else { g.addColorStop(0, light); g.addColorStop(0.42, light); g.addColorStop(1, dull); }
      ink.globalAlpha = 1 - rest * 0.5;
      ink.fillStyle = g;
      ink.beginPath();
      ink.arc(x, y, r, 0, Math.PI * 2);
      ink.fill();
      ink.globalAlpha = 1;
    };
    const rim = (d: Disc, front: boolean, shake: number) => {
      const g = ink.createLinearGradient(d.x - d.w / 2, 0, d.x + d.w / 2, 0);
      g.addColorStop(0, shade); g.addColorStop(0.3, amber); g.addColorStop(0.5, "#ffe2a4"); g.addColorStop(0.7, amber); g.addColorStop(1, shade);
      ink.strokeStyle = g;
      ink.globalAlpha = front ? 1 : 0.55;
      ink.lineWidth = front ? 2.6 : 1.3;
      ink.beginPath();
      ink.ellipse(d.x, d.y + shake, d.w / 2, d.h / 2, 0, front ? 0 : Math.PI, front ? Math.PI : Math.PI * 2);
      ink.stroke();
      ink.globalAlpha = 1;
    };
    const mesh = (d: Disc, shake: number) => {
      ink.save();
      ink.beginPath();
      ink.ellipse(d.x, d.y + shake, d.w / 2, d.h / 2, 0, 0, Math.PI * 2);
      ink.clip();
      ink.fillStyle = amber;
      ink.globalAlpha = 0.09;
      ink.fillRect(d.x - d.w / 2, d.y - d.h, d.w, d.h * 2);
      ink.globalAlpha = 0.3;
      ink.strokeStyle = amber;
      ink.lineWidth = 0.8;
      ink.beginPath();
      // Threads toward the viewer lean outward, so that the disc lies flat.
      for (let x = -d.w / 2; x <= d.w / 2; x += 11) { ink.moveTo(d.x + x * 0.96, d.y - d.h / 2 + shake); ink.lineTo(d.x + x * 1.04, d.y + d.h / 2 + shake); }
      for (let k = 1; k < 5; k++) { const y = d.y + shake + d.h * (k / 5 - 0.5); ink.moveTo(d.x - d.w / 2, y); ink.lineTo(d.x + d.w / 2, y); }
      ink.stroke();
      ink.restore();
    };

    const draw = (t: number) => {
      ink.clearRect(0, 0, wide, high);
      // A mesh gives way a little while shares land on it.
      const shakes = discs.map((_, k) => {
        let sum = 0;
        for (const d of drops) if (d.fate === k && t > d.end && t < d.end + 0.5) sum += Math.sin((t - d.end) * 40) * Math.exp(-(t - d.end) * 9);
        return Math.max(-2.4, Math.min(2.4, sum * 0.7));
      });
      discs.forEach((d, k) => { mesh(d, shakes[k]!); rim(d, false, shakes[k]!); });
      const falling: Drop[] = [];
      const at = (d: Drop) => {
        const own = t - d.at;
        if (own <= 0) return;
        let k = d.times.findIndex((x) => own < x);
        const done = k < 0;
        if (done) k = d.times.length - 1;
        const since = done ? 0 : own - d.times[k - 1]!, y = done ? d.path[k]! : d.path[k - 1]! + d.speeds[k - 1]! * since + (PULL * since * since) / 2;
        const p = Math.min(1, own / d.times.at(-1)!), soft = p * p * (3 - 2 * p), hop = done ? Math.abs(Math.sin((t - d.end) * 13)) * 9 * Math.exp(-(t - d.end) * 8) : 0;
        bead(d.from + (d.to - d.from) * soft, y - hop + (done && d.fate >= 0 ? shakes[d.fate]! : 0), d.size, d.owned, d.fate >= 0 ? Math.min(1, Math.max(0, (t - d.end) * 3)) : 0);
      };
      for (const d of drops) if (t < d.end) falling.push(d); else at(d);
      discs.forEach((d, k) => rim(d, true, shakes[k]!));
      falling.forEach(at);
    };

    const step = (now: number) => {
      begun ||= now;
      const t = (now - begun) / 1000;
      draw(t);
      frame = t < last ? requestAnimationFrame(step) : 0;
    };
    measure();
    if (still) draw(1e3); else frame = requestAnimationFrame(step);
    // The names, the letters and the window can move the meshes: then it is drawn as it lies.
    const seen = new ResizeObserver(() => { measure(); if (!frame) draw(1e3); });
    seen.observe(room);
    for (const el of room.querySelectorAll("[data-slot]")) seen.observe(el.parentElement!);
    return () => { cancelAnimationFrame(frame); seen.disconnect(); };
  }, [mark, still]);
  return <canvas ref={at} className={css.fall} aria-hidden="true" />;
}
