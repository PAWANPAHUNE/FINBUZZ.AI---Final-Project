import { allowed, laid, type Fence, type Heights, type Plot, type Row } from "./ground";
import type { Words } from "./scene";
import styles from "./plots.module.css";

const WIDE = 720, DEEP = 504, LETTER = 8, PAD = 8, LINE = 18;

/** The same ground from straight above, as a plan. For who wants no movement, and without WebGL. */
export function FlatPlots({ plots, rows, fence, words, heights, marks, onPoint, onChoose }: {
  plots: Plot[]; rows: Row[]; fence: Fence | null; words: Words; heights: Heights; marks: number[]; onPoint: (n: number | null) => void; onChoose: (n: number) => void;
}) {
  const rects = laid(plots.map((p) => p.share), rows, WIDE, DEEP), most = Math.max(heights.high, -heights.low) || 1;
  return (
    <svg className={styles.flat} viewBox={`${-WIDE / 2} ${-DEEP / 2} ${WIDE} ${DEEP}`} aria-hidden="true" onPointerLeave={() => onPoint(null)}>
      {rects.map((q, n) => {
        const { key, share, gain } = plots[n]!, cut = allowed(q, share, fence);
        if (q.wide * q.deep < 1) return null;
        const tone = !gain ? "level" : `${gain > 0 ? "gain" : "loss"}${Math.abs(gain) > most / 2 ? 2 : 1}`;
        const fits = (says: string, lines: number) => says.length * LETTER + PAD * 2 < q.wide && lines * LINE + PAD < q.deep;
        const lines = [words.name(n), words.share(n), words.gain(n)].filter((says, k) => fits(says, k + 1));
        return (
          <g key={key} onPointerMove={(e) => e.pointerType !== "touch" && onPoint(n)} onPointerUp={(e) => (e.pointerType === "touch" ? onPoint(n) : onChoose(n))}>
            <rect className={styles.plot} data-tone={tone} data-marked={marks.length === 1 && marks[0] === n ? "" : undefined} x={q.x} y={q.z} width={q.wide} height={q.deep} />
            {cut && <path className={fence!.own ? `${styles.fence} ${styles.own}` : styles.fence} d={cut.acrossX ? `M${q.x + q.wide * cut.part} ${q.z}V${q.z + q.deep}` : `M${q.x} ${q.z + q.deep * cut.part}H${q.x + q.wide}`} />}
            {lines.map((says, k) => <text key={k} className={k ? undefined : styles.strong} x={q.x + PAD} y={q.z + PAD + LINE * (k + 0.7)}>{says}</text>)}
          </g>
        );
      })}
    </svg>
  );
}
