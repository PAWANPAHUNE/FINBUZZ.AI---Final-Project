import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { Link } from "react-router";
import { wantsStill } from "../land/view";
import { Icon, type IconName } from "../lib/Icon";
import { useRoom } from "../lib/useRoom";
import { flow, newPose, poseOf, pour } from "../metal/pose";
import { forge, type Metal, type Piece } from "../metal/smith";
import styles from "./harness.module.css";
import type { Yours } from "./may";
import { along, edge, pathOf, planOf, wayOf, type Plan, type Spot } from "./place";

export interface Use { key: string; name: string; says: string; icon: IconName; to: string }
type Side = "uses" | "asks" | "never";

const STILL = 1.65;
/** Room around the picture for the light that metal throws. A phone has less beside it. */
const roomOf = (p: Plan) => (p.narrow ? 14 : 26);
/** Under the picture: the next steps, and the corner of the ask bar. */
const footOf = () => 118;

/** The harness as a place. Left of the fence stands what agents use as they like. The one gate is the
 *  yes of the person, and what no agent can change lies behind the closed part. Whatever the hand
 *  points at, the silver tries to go there: up to the well, up to the gate, or nowhere. */
export function Fence({ uses, asks, never, waits, works, agents }: { uses: Use[]; asks: Yours[]; never: Yours[]; waits: number; works: boolean; agents: number }) {
  const holder = useRef<HTMLDivElement>(null), canvas = useRef<HTMLCanvasElement>(null), piece = useRef<Piece | null>(null);
  const { width, tall } = useRoom(holder, footOf), [near, setNear] = useState<{ side: Side; n: number } | null>(null);
  const plan = useMemo(() => (width ? planOf(width, tall, uses.length, asks.length, never.length) : null), [width, tall, uses.length, asks.length, never.length]);
  const goal = plan && near ? goalOf(plan, near) : null;
  const now = useRef({ plan, goal, near, waits, works });
  now.current = { plan, goal, near, waits, works };

  useEffect(() => {
    const shown = newPose(), wanted = newPose(), still = wantsStill();
    let gone = 0, swells = 0, way: ReturnType<typeof wayOf> | null = null;
    piece.current = forge(canvas.current!, (metal, t, dt) => {
      const { plan: p, goal: to, near: at, waits: open, works: busy } = now.current;
      if (!p) return false;
      const step = still ? 1 : 1 - Math.exp(-dt * 9);
      if (to) way = to;
      gone += ((to ? 1 : 0) - gone) * step;
      swells += ((open || at?.side === "asks" ? 1 : 0) - swells) * step;
      poseOf(busy ? "thinks" : "rests", still ? STILL : t, wanted);
      const far = still ? (shown.set(wanted), 0) : flow(shown, wanted, dt);
      const ROOM = roomOf(p);
      metal.soft = [p.core.r * 0.13, 3];
      draw(metal, p, shown, still ? 9 : t);
      if (way && gone > 0.02) stream(metal, p, way, gone);
      const r = p.gate.r * (1 + 0.13 * swells + (open && !still ? 0.05 * Math.sin(t * 2.4) : 0)) * out((still ? 9 : t - 0.5) / 0.9);
      metal.add(ROOM + p.gate.x, ROOM + p.gate.y, r, { gold: true });
      return !still && (t < 2 || busy || open > 0 || far > 0.01 || Math.abs((to ? 1 : 0) - gone) > 0.01);
    });
    if (!piece.current) canvas.current!.dataset.plain = "";
    return () => piece.current?.stop();
  }, []);
  useEffect(() => piece.current?.wake(1200), [plan, near, waits, works]);

  const place = (side: Side, n: number, at: Spot, one: Yours | Use) => (
    <li key={one.key} className="arrive" style={{ "--n": n + (side === "uses" ? 5 : 9), left: at.x, top: at.y, "--room": `${Math.round(at.x - (plan?.well ?? 0) - 12)}px` } as CSSProperties} data-side={side}
      onPointerEnter={() => setNear({ side, n })} onPointerLeave={() => setNear(null)} onFocus={() => setNear({ side, n })} onBlur={() => setNear(null)}>
      <Link to={one.to} viewTransition><i><Icon name={one.icon} /></i><span><b>{one.name}</b>{"says" in one && <small>{one.says}</small>}</span></Link>
    </li>
  );
  return (
    <div ref={holder} className={styles.fence} style={{ height: plan?.height ?? 400, "--well": `${plan?.well ?? 0}px` } as CSSProperties} data-narrow={plan?.narrow ? "" : undefined} data-on={near?.side}>
      <canvas ref={canvas} aria-hidden="true" style={plan ? { left: -roomOf(plan), top: -roomOf(plan), width: plan.width + 2 * roomOf(plan), height: plan.height + 2 * roomOf(plan) } : undefined} />
      {plan && (
        <>
          <svg aria-hidden="true" width={plan.width} height={plan.height}>
            {plan.uses.map((_, n) => <path key={n} d={pathOf(goalOf(plan, { side: "uses", n }))} data-near={near?.side === "uses" && near.n === n ? "" : undefined} />)}
            <path d={pathOf(goalOf(plan, { side: "asks", n: 0 }))} data-near={near?.side === "asks" ? "" : undefined} />
            {plan.asks.map((at, n) => <path key={`a${n}`} className={styles.after} d={pathOf(wayOf(edge(plan.gate, at, plan.gate.r + 6), edge(at, plan.gate, plan.well + 3), plan.narrow))} />)}
          </svg>
          <h2 className={styles.head} style={{ left: plan.heads.uses.x, top: plan.heads.uses.y }} data-side="uses">They use freely</h2>
          <ul aria-label="What agents use freely">{plan.uses.map((at, n) => place("uses", n, at, uses[n]!))}</ul>
          <p className={styles.core} style={{ left: plan.core.x, top: plan.core.y + plan.core.r + 8 }}><b>{agents} agents</b><small>{works ? "at work now" : "at rest"}</small></p>
          <Link className={styles.gate} style={{ left: plan.gate.x, top: plan.gate.y } as CSSProperties} to="/app/approvals" viewTransition><b>Your yes</b><small>{waits ? `${waits} ${waits === 1 ? "waits" : "wait"}` : "nothing waits"}</small></Link>
          {asks.length > 0 && <h2 className={styles.head} style={{ left: plan.heads.asks.x, top: plan.heads.asks.y }}>{plan.narrow ? "After your yes" : "They change after your yes"}</h2>}
          <ul aria-label="What agents change after your yes">{plan.asks.map((at, n) => place("asks", n, at, asks[n]!))}</ul>
          <h2 className={styles.head} style={{ left: plan.heads.never.x, top: plan.heads.never.y }}>Only you change</h2>
          <ul aria-label="What only you change">{plan.never.map((at, n) => place("never", n, at, never[n]!))}</ul>
        </>
      )}
    </div>
  );
}

const out = (k: number) => 1 - (1 - Math.min(1, Math.max(0, k))) ** 4;

/** The way that silver takes from the Core: to a thing it uses, or to the gate and no further. What
 *  only the person changes has no way: it ends at the fence. */
function goalOf(p: Plan, { side, n }: { side: Side; n: number }): ReturnType<typeof wayOf> {
  const to = side === "uses" ? p.uses[n]! : side === "asks" ? p.gate : p.narrow ? { x: p.never[n]!.x, y: p.gate.y } : { x: p.gate.x, y: p.never[n]!.y };
  return wayOf(edge(p.core, to, p.core.r * 0.9), edge(to, p.core, side === "uses" ? p.well + 5 : side === "asks" ? p.gate.r + 11 : 9), p.narrow);
}

function draw(metal: Metal, p: Plan, pose: ReturnType<typeof newPose>, t: number): void {
  const k = out(t / 0.9), ROOM = roomOf(p);
  for (const { from, to } of p.fence) {
    const wide = Math.abs(to.x - from.x) / 2, high = Math.abs(to.y - from.y) / 2;
    if (wide < 1) metal.add(ROOM + from.x, ROOM + (from.y + to.y) / 2, 3.2, { h: high * k, corner: 3.2 });
    else metal.add(ROOM + (from.x + to.x) / 2, ROOM + from.y, wide * k, { h: 3.2, corner: 3.2 });
  }
  pour(metal, pose, ROOM + p.core.x, ROOM + p.core.y, p.core.r);
}

/** Silver on its way: a thin neck out of the Core, and the drop that leads it. */
function stream(metal: Metal, p: Plan, way: ReturnType<typeof wayOf>, k: number): void {
  const head = p.narrow ? 7 : 8.5, MANY = 18, ROOM = roomOf(p);
  for (let n = 1; n <= MANY; n++) {
    const at = along(way, (n / MANY) * k), last = n === MANY;
    metal.add(ROOM + at.x, ROOM + at.y, last ? head * Math.min(1, k * 1.6) : (0.7 + 3.6 * (1 - n / MANY) ** 2) * Math.min(1, k * 2));
  }
}
