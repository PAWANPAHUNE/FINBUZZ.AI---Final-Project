import { useEffect, useMemo, useRef } from "react";
import { Link } from "react-router";
import { wantsStill } from "../land/view";
import { useRoom } from "../lib/useRoom";
import { forge, type Metal, type Piece } from "../metal/smith";
import type { Drop } from "./day";
import { placeDrops, type Placed, type Scene } from "./place";
import styles from "./today.module.css";

/** Room around the picture for the light that metal throws. A small screen has less beside it. */
const roomOf = (scene: Scene) => (scene.width < 1100 ? 16 : 34);
const out = (k: number) => 1 - (1 - Math.min(1, Math.max(0, k))) ** 4;

/** The day as metal: a bar, which is the close before, and one drop for each thing, as low or as high
 *  as it moved. Gold is the person's own money, silver is the market. `near`: the symbol that the
 *  person looks at, here or in the list beside it. */
export function Drops({ drops, gold = true, near, onNear, bar, to }: {
  drops: Drop[]; gold?: boolean; near: string; onNear: (symbol: string) => void; bar: string; to?: (drop: Drop) => string;
}) {
  const holder = useRef<HTMLDivElement>(null), canvas = useRef<HTMLCanvasElement>(null), piece = useRef<Piece | null>(null);
  const { width, tall } = useRoom(holder, footOf);
  const scene = useMemo(() => (width ? placeDrops(drops, width, gold, tall) : null), [drops, width, gold, tall]);
  const now = useRef({ scene, near, gold });
  now.current = { scene, near, gold };

  useEffect(() => {
    const lift = new Map<string, number>(), still = wantsStill();
    piece.current = forge(canvas.current!, (metal, t, dt) => now.current.scene !== null && pour(metal, now.current.scene, still ? 9 : t, now.current.near, now.current.gold, lift, still ? 1 : 1 - Math.exp(-dt * 11)));
    if (!piece.current) canvas.current!.dataset.plain = "";
    return () => piece.current?.stop();
  }, []);
  useEffect(() => piece.current?.wake(900), [scene, near]);

  return (
    <div ref={holder} className={styles.drops} style={{ height: scene?.height, "--words": `${scene?.words ?? 0}px` }} data-near={near ? "" : undefined}>
      <canvas ref={canvas} aria-hidden="true" style={scene ? { left: -roomOf(scene), top: -roomOf(scene), width: scene.width + 2 * roomOf(scene), height: scene.height + 2 * roomOf(scene) } : undefined} />
      {scene && <p className={styles.bar} style={{ left: scene.bars[0]!.from, top: scene.says.y, maxWidth: scene.says.wide }}>{bar}</p>}
      <ul>
        {scene?.drops.map((p, n) => {
          const up = p.y < p.bar, low = p.y + p.r;
          return (
            <li key={p.drop.symbol} className="arrive" data-near={near === p.drop.symbol ? "" : undefined} data-up={up ? "" : undefined}
              style={{ "--n": n + 4, left: p.x - scene.pitch / 2, width: scene.pitch, top: up ? p.y - p.r - scene.words : Math.min(p.y - p.r, p.bar), height: up ? p.bar - (p.y - p.r - scene.words) : low + scene.words - Math.min(p.y - p.r, p.bar) }}
              onPointerEnter={() => onNear(p.drop.symbol)} onPointerLeave={() => onNear("")} onFocus={() => onNear(p.drop.symbol)} onBlur={() => onNear("")}>
              <Words p={p} to={to} />
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/** The ask bar, and what wants a look where the screen is high enough to show it too, with the row of
 *  words under it. */
const FOOT = 92, LOOKS = 226, HIGH_ENOUGH = 840;

const footOf = (screen: number) => FOOT + (screen >= HIGH_ENOUGH ? LOOKS : 0);

function Words({ p: { drop }, to }: { p: Placed; to?: ((drop: Drop) => string) | undefined }) {
  const says = (
    <span className={styles.words}>
      <b>{drop.name}</b>
      <span className={drop.move === null ? "why" : drop.move < 0 ? "loss" : drop.move > 0 ? "gain" : ""}>{drop.moveText || "not known"}</span>
      {drop.partText && <small>{drop.partText} of all</small>}
    </span>
  );
  return to ? <Link to={to(drop)} viewTransition>{says}{drop.partText && <span className="sr">, {drop.partText} of your money</span>}</Link> : <span>{says}</span>;
}

/** Draws one moment. True while something still flows. */
function pour(metal: Metal, scene: Scene, t: number, near: string, gold: boolean, lift: Map<string, number>, step: number): boolean {
  metal.soft = gold ? [2, 6] : [6, 2];
  const ROOM = roomOf(scene);
  let flows = t < 2.4;
  for (const { y, from, to } of scene.bars) {
    const k = out(t / 0.7), half = ((to - from) / 2) * k;
    metal.add(ROOM + (from + to) / 2, ROOM + y, half, { h: 3, corner: 3, gold });
  }
  scene.drops.forEach((p, n) => {
    const k = out((t - 0.18 - n * 0.045) / 0.85);
    if (k <= 0) return;
    const wanted = near === p.drop.symbol ? 1 : 0, was = lift.get(p.drop.symbol) ?? 0, is = was + (wanted - was) * step;
    lift.set(p.drop.symbol, is);
    if (Math.abs(wanted - is) > 0.01) flows = true;
    const x = ROOM + p.x, bar = ROOM + p.bar, side = p.y > p.bar ? 1 : -1;
    const y = bar + (p.y - p.bar) * k, r = p.r * (0.35 + 0.65 * k) * (1 + 0.07 * is), end = y - side * r * 0.9;
    // The neck: thick where it leaves the bar and where it meets the drop.
    metal.add(x, (bar + end) / 2, 1.7, { h: Math.abs(end - bar) / 2 + 2, corner: 1.7, gold });
    metal.add(x, bar + side * 3, Math.min(13, r * 0.42) * k, { h: 4, corner: 4, gold });
    metal.add(x, end + side * 1, Math.min(9, r * 0.3) * k, { h: 6 * k, gold });
    metal.add(x, y, r, { h: r * 1.03, gold });
  });
  return flows;
}
