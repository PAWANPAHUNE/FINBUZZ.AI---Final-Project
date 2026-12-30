import { useId } from "react";
import styles from "./places.module.css";

/** A round glass with silver in it: as full as the model has left. Dashed: nobody knows yet. */
export function Vessel({ part, r }: { part: number | null; r: number }) {
  const id = useId(), inner = r - 6, y = r + inner - 2 * inner * (part ?? 0);
  return (
    <svg className={styles.vessel} viewBox={`0 0 ${2 * r} ${2 * r}`} aria-hidden="true">
      <defs>
        <linearGradient id={`${id}s`} x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="var(--c-ink)" /><stop offset=".45" stopColor="var(--c-light)" /><stop offset=".62" stopColor="var(--c-ink-2)" /><stop offset="1" stopColor="var(--c-line-2)" /></linearGradient>
        <clipPath id={`${id}c`}><circle cx={r} cy={r} r={inner} /></clipPath>
      </defs>
      <circle cx={r} cy={r} r={r - 1.5} fill="var(--c-land)" stroke={part === null ? "var(--c-line-2)" : `url(#${id}s)`} strokeWidth="2" strokeDasharray={part === null ? "3 5" : undefined} />
      {part !== null && part > 0 && (
        <g clipPath={`url(#${id}c)`}>
          <rect x="0" y={y} width={2 * r} height={2 * r} fill={`url(#${id}s)`} />
          {part < 1 && <ellipse cx={r} cy={y} rx={inner} ry="2.5" fill="var(--c-ink)" />}
        </g>
      )}
    </svg>
  );
}
