// The picture of the sign-in page. Two pieces of metal in one place: the ring of the agents and, in
// the middle of it, the drop that decides. They never touch.
import { wantsStill } from "../land/view";
import { forge, type Piece } from "../metal/smith";

export interface Ring {
  holder: HTMLElement;
  /** Somebody types: the drop answers. */
  beat: () => void;
  refuse: () => void;
  /** Silver flows to the first place, amber to the second, and both go out there. */
  home: (silver: DOMRect | null, amber: DOMRect | null) => Promise<void>;
}

const BEADS = 9, TAU = Math.PI * 2, HOME_MS = 760, CURVE = "cubic-bezier(.22, 1, .36, 1)";
const out = (k: number) => 1 - (1 - Math.min(1, Math.max(0, k))) ** 4;

/** Null where a browser cannot draw metal: the stylesheet shows a plain ring then. */
export function ring(holder: HTMLElement): Ring | null {
  const paper = () => {
    const canvas = document.createElement("canvas");
    canvas.setAttribute("aria-hidden", "true");
    holder.append(canvas);
    return canvas;
  };
  const still = wantsStill(), silver = paper(), amber = paper();
  let beat = 0, dull = 0, refused = 0, closes = 0;
  const pieces = [
    forge(silver, (metal, t, dt) => {
      const at = still ? 2.4 : t, r = Math.min(metal.width, metal.height) * 0.36, k = still ? 1 : out(t / 1.5);
      refused *= Math.exp(-dt * 1.4);
      dull += (Math.min(1, refused) - dull) * (1 - Math.exp(-dt * 9));
      metal.dull = dull * 0.8;
      metal.soft = [r * 0.15, 1];
      // Drops that run round one after another and close to a ring. It never stands quite still.
      for (let i = 0; i < BEADS; i++) {
        const a = (i / BEADS) * TAU + at * 0.16 + (1 - k) * (2.4 - i * 0.18), far = r * (0.86 + 0.028 * Math.sin(at * 0.9 + i * 1.7)) * (0.3 + 0.7 * k) * (1 - closes);
        metal.add(metal.width / 2 + Math.cos(a) * far, metal.height / 2 + Math.sin(a) * far, r * (0.245 + 0.055 * Math.sin(at * 0.7 + i * 2.3)) * (0.35 + 0.65 * k));
      }
      return !still;
    }),
    forge(amber, (metal, t, dt) => {
      const r = Math.min(metal.width, metal.height) * 0.36, k = still ? 1 : out((t - 0.7) / 1.0), at = still ? 2.4 : t;
      beat *= Math.exp(-dt * 5);
      metal.soft = [1, r * 0.05];
      const size = r * (0.27 + 0.045 * beat + 0.008 * Math.sin(at * 1.6)) * k;
      metal.add(metal.width / 2, metal.height / 2 - r * 0.05 * beat, size * (1 - 0.05 * beat), { h: size * (1 + 0.07 * beat), gold: true });
      return !still;
    }),
  ];
  if (pieces.includes(null)) {
    pieces.forEach((p) => p?.stop());
    silver.remove();
    amber.remove();
    holder.dataset.plain = "";
    return null;
  }
  const wake = () => (pieces as Piece[]).forEach((p) => p.wake(1500));
  const flies = (canvas: HTMLCanvasElement, to: DOMRect | null, part: number) => {
    const from = canvas.getBoundingClientRect(), end = { opacity: 0, offset: 1 };
    if (!to) return canvas.animate([{ opacity: 1 }, end], { duration: 300, fill: "forwards" }).finished;
    const x = to.x + to.width / 2 - from.x - from.width / 2, y = to.y + to.height / 2 - from.y - from.height / 2, scale = to.height / (from.height * part);
    return canvas.animate([
      { transform: "none", opacity: 1, easing: CURVE },
      { transform: `translate(${x}px, ${y}px) scale(${scale})`, opacity: 1, offset: 0.86 },
      { transform: `translate(${x}px, ${y}px) scale(${scale})`, ...end },
    ], { duration: HOME_MS, fill: "forwards" }).finished;
  };
  return {
    holder,
    beat: () => { beat = 1; wake(); },
    refuse: () => { refused = 1.6; wake(); },
    home: async (toSilver, toAmber) => {
      const from = performance.now();
      // The ring draws together into the one drop that the ask bar shows.
      const close = () => { closes = out((performance.now() - from) / 420); if (closes < 1) requestAnimationFrame(close); };
      close();
      wake();
      await Promise.all([flies(silver, toSilver, 0.36), flies(amber, toAmber, 0.2)]).catch(() => undefined);
      (pieces as Piece[]).forEach((p) => p.stop());
      holder.remove();
    },
  };
}
