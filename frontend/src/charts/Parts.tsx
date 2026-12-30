import { figure } from "../lib/figures";
import { Copy } from "../capability/Copy";
import styles from "./charts.module.css";
import type { Shown } from "./Plot";
import type { Read } from "./read";
import { Reading } from "./Reading";

const R = 92, MIDDLE = 100;

/** At most six parts of a whole, each with its name and its given figure. No share is worked out. */
export function Pie({ read, at, onRead }: Shown) {
  const values = read.rows[0]!.values as number[];
  const whole = values.reduce((sum, v) => sum + v, 0);
  let begun = 0;
  const arcs = values.map((v) => { const from = begun; begun += v / whole; return { from, to: begun }; });
  const point = (part: number) => `${(MIDDLE + R * Math.sin(2 * Math.PI * part)).toFixed(2)} ${(MIDDLE - R * Math.cos(2 * Math.PI * part)).toFixed(2)}`;
  return (
    <div className={styles.pie}>
      <Reading label={`${read.title}. Arrow keys read it one by one.`} count={values.length} at={at} say={read.say} onRead={onRead}>
        <svg className="plot" width="200" height="200" viewBox="0 0 200 200" aria-hidden="true">
          {arcs.map(({ from, to }, n) => {
            const look = { className: `part s${n + 1}${at === n ? " is-read" : ""}`, onPointerMove: () => onRead(n), onPointerDown: () => onRead(n) };
            if (to === from) return null;
            if (to - from > 0.9999) return <circle key={n} {...look} cx={MIDDLE} cy={MIDDLE} r={R} />;
            return <path key={n} {...look} d={`M${MIDDLE} ${MIDDLE}L${point(from)}A${R} ${R} 0 ${to - from > 0.5 ? 1 : 0} 1 ${point(to)}Z`} />;
          })}
        </svg>
      </Reading>
      <ul className={styles.parts}>
        {values.map((v, n) => <li key={n} className={at === n ? styles.read : undefined}><Swatch row={n} square /><span>{figure(read.x[n])}</span><span className={styles.figure}>{figure(v, read.unit)}</span></li>)}
      </ul>
    </div>
  );
}

/** The colour of a row beside its name. */
export function Swatch({ row, square, look }: { row: number; square?: boolean; look?: string }) {
  return (
    <svg className="plot" width="20" height="12" viewBox="0 0 20 12" aria-hidden="true">
      <g className={look ?? `s${row + 1}`}>{square ? <rect className="bar" x="4" y="0" width="12" height="12" /> : <path className="curve" d="M0 6H20" />}</g>
    </svg>
  );
}

/** How far a figure is from zero, in five steps. Only the colour comes from this. */
export function tone(v: number | null, most: number): "l2" | "l1" | "z" | "g1" | "g2" | undefined {
  if (v === null) return undefined;
  const part = most ? v / most : 0;
  return part <= -0.5 ? "l2" : part < -0.05 ? "l1" : part <= 0.05 ? "z" : part < 0.5 ? "g1" : "g2";
}

/** A table whose cells have a colour. It is itself the table of its figures. */
export function Heat({ read, titleId }: { read: Read; titleId: string }) {
  const most = Math.max(0, ...read.rows.flatMap((r) => r.values.map((v) => Math.abs(v ?? 0))));
  const text = () => [["", ...read.rows.map((r) => r.name)], ...read.table.rows].map((r) => r.map((v) => v ?? "").join("\t")).join("\n");
  return (
    <>
      <div className={`t-wrap ${styles.frame}`} tabIndex={0} role="region" aria-labelledby={titleId}>
        <table className={`t heat ${styles.heat}`} aria-labelledby={titleId}>
          <thead><tr><th scope="col"><span className="sr">Row</span></th>{read.x.map((x, n) => <th scope="col" key={n} className="n">{figure(x)}</th>)}</tr></thead>
          <tbody>
            {read.rows.map((r) => (
              <tr key={r.name}><th scope="row">{r.name}</th>{r.values.map((v, n) => {
                const given = read.table.rows[n]?.[read.table.columns.indexOf(r.name)];
                return <td key={n} className={`n ${v === null ? styles.unknown : tone(v, most)}`}>{v === null ? <><span aria-hidden="true">–</span><span className="sr">{figure(null)}</span></> : figure(given, read.unit === "%" ? "" : read.unit)}</td>;
              })}</tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="row small quiet"><span>{read.unit === "%" ? "In percent. " : ""}The stronger the colour, the further from zero.</span><Copy text={text} what="Copy figures" /></div>
    </>
  );
}
