import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import { Metal, type Point, type Shape } from "./metal";

// The whole arrival is over within 900 milliseconds, whatever a shape would like to wait.
const ARRIVE = 580, LONGEST_WAIT = 300, CHANGE = 460, REST = 0.75;
const out = (k: number) => 1 - Math.pow(1 - Math.min(Math.max(k, 0), 1), 4);
const between = (a: readonly Point[], b: readonly Point[], k: number): Point[] =>
  b.map((to, i) => { const from = a[i] ?? a.at(-1) ?? to; return [0, 1, 2].map((j) => from[j]! + (to[j]! - from[j]!) * k) as unknown as Point; });
const gone = (path: readonly Point[]): Point[] => path.map(([x, y]) => [x, y, 0]);

/** The width of an element, 0 before it is known. */
export function useWidth(ref: RefObject<HTMLElement | null>): number {
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const read = () => setWidth(Math.round(el.clientWidth));
    read();
    if (typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(read);
    watch.observe(el);
    return () => watch.disconnect();
  }, [ref]);
  return width;
}

const calm = () => typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Draws the shapes and lets them flow from what they were to what they are. It draws only while
 *  something moves. The light in the metal follows the pointer over the canvas's parent. */
export function useMetal(canvas: RefObject<HTMLCanvasElement | null>, size: { width: number; height: number }, shapes: readonly Shape[],
  { still = false, soft = [8, 5] as readonly [number, number] } = {}) {
  const [plain, setPlain] = useState(false);
  const it = useRef<{ metal: Metal | null; now: Map<string, Shape>; from: Map<string, readonly Point[]>; to: readonly Shape[]; began: number; first: boolean; light: number; aim: number; frame: number }>(
    { metal: null, now: new Map(), from: new Map(), to: [], began: 0, first: true, light: REST, aim: REST, frame: 0 });
  const quiet = still || calm();
  const was = useRef("");

  const draw = useRef(() => {});
  draw.current = () => {
    const s = it.current;
    cancelAnimationFrame(s.frame);   // called from outside too: never two loops at once
    s.frame = 0;
    if (!s.metal) return;
    const past = performance.now() - s.began, time = s.first ? ARRIVE : CHANGE;
    let busy = false;
    const all: Shape[] = [];
    for (const shape of s.to) {
      const k = quiet ? 1 : (past - (s.first ? Math.min(shape.wait ?? 0, LONGEST_WAIT) : 0)) / time;
      if (k < 1) busy = true;
      const next = { ...shape, path: between(s.from.get(shape.id) ?? shape.path, shape.path, out(k)) };
      s.now.set(shape.id, next);
      all.push(next);
    }
    if (!busy) s.first = false;
    s.light += (s.aim - s.light) * (quiet ? 1 : 0.14);
    if (Math.abs(s.aim - s.light) > 0.002) busy = true;
    s.metal.draw(all, s.light, soft);
    if (busy) s.frame = requestAnimationFrame(() => draw.current());
  };
  const wake = () => { if (!it.current.frame) it.current.frame = requestAnimationFrame(() => draw.current()); };

  useEffect(() => {
    const el = canvas.current, s = it.current;
    if (!el) return;
    try { s.metal = Metal.on(el); } catch { s.metal = null; }
    setPlain(!s.metal);
    was.current = "";   // a new one does not know the size yet
    const room = el.parentElement;
    const follow = (e: PointerEvent) => {
      const box = el.getBoundingClientRect();
      s.aim = 0.15 + 1.2 * Math.min(Math.max((e.clientX - box.left) / box.width, 0), 1);
      wake();
    };
    const leave = () => { s.aim = REST; wake(); };
    if (!quiet) { room?.addEventListener("pointermove", follow); room?.addEventListener("pointerleave", leave); }
    return () => {
      cancelAnimationFrame(s.frame);
      s.frame = 0;
      room?.removeEventListener("pointermove", follow);
      room?.removeEventListener("pointerleave", leave);
      s.metal?.end();
      s.metal = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [canvas, quiet]);

  const { width, height } = size;
  const key = JSON.stringify(shapes);
  useEffect(() => {
    const s = it.current;
    if (!s.metal || !width) return;
    const measure = `${width}x${height}`, resized = was.current !== measure;
    if (resized) s.metal.fit(width, height);
    const jump = resized && was.current !== "";
    was.current = measure;
    s.from = new Map(shapes.map((shape) => {
      const before = jump ? shape.path : s.now.get(shape.id)?.path;
      return [shape.id, before && before.length === shape.path.length ? before : shape.from ?? gone(shape.path)];
    }));
    s.now = new Map([...s.now].filter(([id]) => shapes.some((x) => x.id === id)));
    s.to = shapes;
    s.began = performance.now();
    s.metal.dye();
    // The first picture is drawn at once, so that nothing flashes.
    draw.current();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, width, height, plain, quiet]);

  return plain;
}
