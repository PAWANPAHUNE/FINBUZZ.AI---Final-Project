import { useEffect, useMemo, useRef } from "react";
import { wantsStill } from "../land/view";
import { useRoom } from "../lib/useRoom";
import { forge, type Metal, type Piece } from "../metal/smith";
import styles from "./first.module.css";

const BAR = 6, NARROW = 620;
/** Room around the picture for the light that metal throws, never more than the page has beside it. */
const overOf = (width: number) => (width < NARROW ? 14 : width < 1100 ? 20 : 28);
const out = (k: number) => 1 - (1 - Math.min(1, Math.max(0, k))) ** 4;
/** Under it: the words with their buttons, and the ask bar. */
const footOf = () => 330;

interface Hung { x: number; y: number; r: number; gold: boolean }

/** The two ways to begin: on the left what nobody owns, in silver, each drop as large as its part;
 *  on the right one drop of amber, which is yours and still falls. */
export function Hang({ parts, near }: { parts: number[]; near: number }) {
  const holder = useRef<HTMLDivElement>(null), canvas = useRef<HTMLCanvasElement>(null), piece = useRef<Piece | null>(null);
  const { width, tall } = useRoom(holder, footOf);
  const high = width < NARROW ? 168 : Math.max(150, Math.min(300, tall));
  const over = overOf(width), scene = useMemo(() => (width ? hang(parts, width, high) : null), [parts, width, high]);
  const now = useRef({ scene, near });
  now.current = { scene, near };
  useEffect(() => {
    const still = wantsStill(), lean = [0, 0];
    piece.current = forge(canvas.current!, (metal, t, dt) => {
      const { scene: s, near: at } = now.current;
      if (!s) return false;
      const step = still ? 1 : 1 - Math.exp(-dt * 9);
      let flows = !still && t < 3;
      lean.forEach((was, n) => { const wanted = at === n + 1 ? 1 : 0; lean[n] = was + (wanted - was) * step; if (Math.abs(wanted - lean[n]!) > 0.01) flows = true; });
      pour(metal, s, still ? 9 : t, lean as [number, number]);
      return flows;
    });
    if (!piece.current) canvas.current!.dataset.plain = "";
    return () => piece.current?.stop();
  }, []);
  useEffect(() => piece.current?.wake(900), [scene, near]);
  return (
    <div ref={holder} className={styles.hang} style={{ height: high }} aria-hidden="true">
      <canvas ref={canvas} style={{ left: -over, top: -over, width: width + 2 * over, height: high + 2 * over }} />
    </div>
  );
}

interface Scene { over: number; bars: { from: number; to: number; gold: boolean }[]; hung: Hung[] }

/** The same halves as the words below: two columns with a gap. */
export function hang(parts: number[], width: number, high: number): Scene {
  const gap = width < NARROW ? 24 : 64, half = (width - gap) / 2, most = Math.max(...parts);
  const pitch = half / parts.length, largest = Math.min(pitch * 0.46, high * 0.16);
  return {
    over: overOf(width),
    bars: [{ from: 0, to: half, gold: false }, { from: half + gap, to: width, gold: true }],
    hung: [
      ...parts.map((p, n): Hung => { const r = largest * Math.sqrt(p / most); return { x: pitch * (n + 0.5), y: high * (n % 2 ? 0.6 : 0.42) + r, r, gold: false }; }),
      { x: half + gap + half / 2, y: high * 0.64, r: Math.min(half * 0.3, high * 0.26), gold: true },
    ],
  };
}

function pour(metal: Metal, scene: Scene, t: number, lean: [number, number]): void {
  const OVER = scene.over;
  metal.soft = OVER < 20 ? [2, 5] : [5, 7];
  for (const { from, to, gold } of scene.bars) metal.add(OVER + (from + to) / 2, OVER + BAR, ((to - from) / 2) * out(t / 0.7), { h: 3, corner: 3, gold });
  scene.hung.forEach(({ x: at, y: low, r: size, gold }, n) => {
    const k = out((t - 0.2 - (gold ? 0.5 : n * 0.05)) / (gold ? 1.7 : 0.9)), is = lean[gold ? 1 : 0];
    if (k <= 0) return;
    const x = OVER + at, bar = OVER + BAR, y = bar + (low - BAR) * k + 5 * is, r = size * (0.3 + 0.7 * k) * (1 + 0.05 * is), end = y - r * 0.9;
    metal.add(x, (bar + end) / 2, gold ? 2.6 : 1.7, { h: Math.max(1, (end - bar) / 2 + 2), corner: 1.7, gold });
    metal.add(x, bar + 3, Math.min(gold ? 26 : 12, r * 0.42) * k, { h: 4, corner: 4, gold });
    metal.add(x, end + 1, Math.min(gold ? 16 : 8, r * 0.3) * k, { h: 6 * k, gold });
    metal.add(x, y, r, { h: r * 1.03, gold });
  });
}
