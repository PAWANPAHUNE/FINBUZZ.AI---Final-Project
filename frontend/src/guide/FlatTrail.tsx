import { useMemo } from "react";
import { DEEP, WIDE } from "../land/view";
import { above, contour, type Fine, type Point } from "../tour/field";
import styles from "./guide.module.css";
import { landOf, routeOf, wrapped, type Spot } from "./hills";

const UNIT = 80, FINE = 6;

/** The guide as a printed map: the same hills and the same route, from straight above. */
export function FlatTrail({ spots, names, been, now, onPoint, onChoose }: { spots: Spot[]; names: string[]; been: boolean[]; now: number; onPoint: (n: number | null) => void; onChoose: (n: number) => void }) {
  const drawn = useMemo(() => {
    const height = landOf(spots), across = Math.round(WIDE * FINE) + 1, down = Math.round(DEEP * FINE) + 1, values = new Float64Array(across * down);
    for (let y = 0; y < down; y++) for (let x = 0; x < across; x++) values[y * across + x] = height(x / FINE - WIDE / 2, y / FINE - DEEP / 2);
    const fine: Fine = { values, across, down, perSector: FINE, perWeek: FINE }, most = Math.max(1, ...spots.map((p) => p.count));
    const levels = Array.from({ length: most }, (_, n) => n + 1);
    return { hills: levels.map((l) => ({ l, tone: Math.ceil((l / most) * 4), d: above(fine, l - 0.001).map((g) => `${path(g)}Z`).join("") })), lines: levels.map((l) => contour(fine, l - 0.001).map(path).join("")) };
  }, [spots]);
  const x = (p: { x: number }) => (p.x + WIDE / 2) * UNIT, y = (p: { z: number }) => (p.z + DEEP / 2) * UNIT;
  const route = (steps: { x: number; z: number }[]) => steps.map((p, n) => `${n ? "L" : "M"}${x(p).toFixed(1)} ${y(p).toFixed(1)}`).join("");
  const steps = routeOf(spots);
  return (
    <svg className={styles.flat} viewBox={`0 0 ${WIDE * UNIT} ${DEEP * UNIT}`} aria-hidden="true" onPointerLeave={() => onPoint(null)}>
      {drawn.hills.map(({ l, tone, d }) => <path key={l} className={styles.hill} data-tone={tone} fillRule="evenodd" d={d} />)}
      {drawn.lines.map((d, n) => <path key={n} className={styles.contour} d={d} />)}
      <path className={styles.ahead} d={route(steps)} />
      <path className={styles.walked} d={route(steps.filter((s) => s.at <= now))} />
      {spots.map((p, n) => (
        <g key={n} className={styles.spot} onPointerMove={(e) => e.pointerType !== "touch" && onPoint(n)} onPointerUp={(e) => (e.pointerType === "touch" ? onPoint(n) : onChoose(n))}>
          <circle className={styles.reach} cx={x(p)} cy={y(p)} r="60" />
          <circle className={[styles.stop, n <= now && styles.lit, been[n] && styles.been].filter(Boolean).join(" ")} cx={x(p)} cy={y(p)} r={n === now ? 11 : 7} />
          {wrapped(names[n]!).map((says, k) => <text key={k} className={n === now ? styles.here : undefined} x={x(p)} y={y(p) + 30 + k * 19}>{says}</text>)}
        </g>
      ))}
    </svg>
  );
}

const path = (line: Point[]) => line.map(([u, v], n) => `${n ? "L" : "M"}${(u * UNIT).toFixed(1)} ${(v * UNIT).toFixed(1)}`).join("");
