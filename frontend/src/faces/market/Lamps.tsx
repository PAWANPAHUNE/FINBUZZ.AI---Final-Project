import { useEffect, useRef } from "react";
import { floorOf, LIFT, type Lamp } from "./floor";
import css from "./face.module.css";

/** One lamp for each share. While its share stands above its average it floats and shines; when it
 *  falls under it, it goes out and lies on the floor. `lit` null: nobody knows, only rings are drawn.
 *  A lamp stands for a count and not for a named share. */
export function Lamps({ n, lit, still }: { n: number; lit: number | null; still: boolean }) {
  const at = useRef<HTMLCanvasElement>(null), wanted = useRef(lit), wake = useRef(() => {});
  wanted.current = lit;
  useEffect(() => {
    const canvas = at.current!, ink = canvas.getContext("2d");
    if (!ink) return;
    const style = getComputedStyle(canvas), hex = (name: string) => style.getPropertyValue(name).trim();
    const light = hex("--c-ink"), dim = hex("--c-ink-2"), glass = hex("--c-sheet-3"), dark = hex("--c-land"), edge = hex("--c-line-2"), sheet = hex("--c-sheet"), mid = hex("--c-light");
    let lamps: Lamp[] = [], frame = 0, before = 0, from = 0;
    // How far each lamp has risen, by its place in the count: 0 on the floor, 1 lit and afloat.
    const risen = new Float32Array(n);
    const order = (l: Lamp) => l.col * rows + l.row;
    let rows = 1;

    const place = () => {
      const b = canvas.getBoundingClientRect(), dpr = Math.min(devicePixelRatio || 1, 2);
      canvas.width = Math.round(b.width * dpr);
      canvas.height = Math.round(b.height * dpr);
      ink.setTransform(dpr, 0, 0, dpr, 0, 0);
      lamps = floorOf(n, b.width, b.height);
      rows = Math.max(0, ...lamps.map((l) => l.row)) + 1;
    };
    const round = (x: number, y: number, rx: number, ry: number, fill: string | CanvasGradient, much = 1) => {
      ink.globalAlpha = much;
      ink.fillStyle = fill;
      ink.beginPath();
      ink.ellipse(x, y, rx, ry, 0, 0, Math.PI * 2);
      ink.fill();
      ink.globalAlpha = 1;
    };
    const glow = (x: number, y: number, r: number, flat: number, much: number) => {
      ink.save();
      ink.globalCompositeOperation = "lighter";
      ink.translate(x, y);
      ink.scale(1, flat);
      const g = ink.createRadialGradient(0, 0, 0, 0, 0, r);
      g.addColorStop(0, light);
      g.addColorStop(0.35, `color-mix(in srgb, ${light} 34%, transparent)`);
      g.addColorStop(1, `color-mix(in srgb, ${light} 0%, transparent)`);
      ink.globalAlpha = much;
      ink.fillStyle = g;
      ink.fillRect(-r, -r, 2 * r, 2 * r);
      ink.restore();
    };
    const draw = () => {
      const { width, height } = canvas.getBoundingClientRect();
      ink.clearRect(0, 0, width, height);
      for (const l of lamps) {
        const up = wanted.current === null ? 0 : risen[order(l)] ?? 0;
        // Its shadow while it lies there, and the light it throws on the floor when it floats.
        round(l.x, l.y + l.r * 0.86, l.r * (1.05 - up * 0.2), l.r * 0.24, dark, 0.75 - up * 0.45);
        if (up > 0.01) glow(l.x, l.y + l.r * 0.9, l.r * 2.3, 0.3, up * 0.42);
      }
      for (const l of lamps) {
        const y = l.y - l.r * LIFT * (risen[order(l)] ?? 0), up = risen[order(l)] ?? 0;
        if (wanted.current === null) {
          ink.setLineDash([3, 5]);
          ink.strokeStyle = edge;
          ink.beginPath();
          ink.arc(l.x, l.y, l.r, 0, Math.PI * 2);
          ink.stroke();
          ink.setLineDash([]);
          continue;
        }
        if (up > 0.01) glow(l.x, y, l.r * 2.5, 1, up * 0.3);
        const off = ink.createRadialGradient(l.x - l.r * 0.34, y - l.r * 0.42, l.r * 0.05, l.x, y, l.r);
        off.addColorStop(0, edge); off.addColorStop(0.32, glass); off.addColorStop(1, sheet);
        round(l.x, y, l.r, l.r, off);
        ink.strokeStyle = edge;
        ink.globalAlpha = 0.55 * (1 - up);
        ink.lineWidth = 1;
        ink.stroke();
        ink.globalAlpha = 1;
        if (up > 0.01) {
          // The light sits inside the glass, a little under its middle, and the rim stays glass.
          const on = ink.createRadialGradient(l.x, y + l.r * 0.12, 0, l.x, y, l.r);
          on.addColorStop(0, "#ffffff"); on.addColorStop(0.3, light); on.addColorStop(0.68, dim); on.addColorStop(0.93, mid); on.addColorStop(1, edge);
          round(l.x, y, l.r, l.r, on, up);
          round(l.x - l.r * 0.32, y - l.r * 0.52, l.r * 0.26, l.r * 0.13, "#ffffff", up * 0.55);
        }
      }
    };
    const step = (now: number) => {
      from ||= now;
      const dt = before ? Math.min(0.05, (now - before) / 1000) : 0.016, since = (now - from) / 1000;
      before = now;
      let moves = false;
      for (let i = 0; i < n; i++) {
        const to = wanted.current !== null && i < wanted.current ? 1 : 0;
        // At first they rise one column after the other. Later each follows the hand at once.
        if (since < (i / n) * 0.55) { moves ||= to > 0; continue; }
        risen[i]! += (to - risen[i]!) * (1 - Math.exp(-dt * 9));
        if (Math.abs(to - risen[i]!) < 0.004) risen[i] = to; else moves = true;
      }
      draw();
      frame = moves ? requestAnimationFrame(step) : 0;
      if (!moves) before = 0;
    };
    const settle = () => { for (let i = 0; i < n; i++) risen[i] = wanted.current !== null && i < wanted.current ? 1 : 0; draw(); };
    wake.current = () => { if (still) settle(); else if (!frame) frame = requestAnimationFrame(step); };
    place();
    if (still) settle(); else wake.current();
    const seen = new ResizeObserver(() => { place(); draw(); });
    seen.observe(canvas);
    return () => { cancelAnimationFrame(frame); seen.disconnect(); wake.current = () => {}; };
  }, [n, still]);
  useEffect(() => wake.current(), [lit]);
  return <canvas ref={at} className={css.lamps} aria-hidden="true" />;
}
