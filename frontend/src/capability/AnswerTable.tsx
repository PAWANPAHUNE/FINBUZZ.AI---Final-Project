import { useCallback, useId, useMemo, useRef, useState, type ReactNode, type UIEvent } from "react";
import type { Known, Table, Value } from "../api/types";
import { figure } from "../lib/figures";
import { Icon } from "../lib/Icon";
import { Cell } from "./Cell";
import { Copy } from "./Copy";
import styles from "./capability.module.css";
import { forSheet, isNumber, isNumeric } from "./words";

/** From here on a table scrolls in a frame of its own, and can be searched. */
const FRAMED = 50;
/** From here on only the rows in sight are in the page. */
const WINDOWED = 200;
const SPARE = 12;
const LONG_TEXT = 48;
const DAY = /^\d{4}-\d{2}-\d{2}/;

type Way = "ascending" | "descending";

/** A table of an answer: sort by a column, find a row, copy it. Values are never changed. */
export function AnswerTable({ table, market = "IN", known = "ok", level: Heading = "h2" }: {
  table: Table; market?: string; known?: Known; level?: "h2" | "h3" | "h4";
}) {
  const [sort, setSort] = useState<{ column: number; way: Way } | null>(null);
  const [asked, setAsked] = useState("");
  const title = useId();
  const units = (column: number) => table.units[column] ?? "";
  const columns = useMemo(() => table.columns.map((name, n) => {
    const numeric = isNumeric(table, n);
    return { name, numeric, day: !numeric && table.rows.every((r) => !r[n] || DAY.test(String(r[n]))), long: !numeric && table.rows.some((r) => String(r[n] ?? "").length > LONG_TEXT) };
  }), [table]);
  const rows = useMemo(() => {
    const wanted = asked.trim().toLowerCase();
    const kept = wanted
      ? table.rows.filter((r) => r.some((v, n) => `${v ?? ""} ${figure(v, table.units[n])}`.toLowerCase().includes(wanted)))
      : table.rows;
    return sort ? [...kept].sort((a, b) => compare(a[sort.column], b[sort.column], sort.way)) : kept;
  }, [table, sort, asked]);
  const inMarket = table.columns.indexOf("Market");

  /** Figures begin with the largest, words with A. The third press gives the order of the answer back. */
  const press = (column: number) => {
    const first: Way = columns[column]!.numeric ? "descending" : "ascending";
    const second: Way = first === "ascending" ? "descending" : "ascending";
    setSort((now) => now?.column !== column ? { column, way: first } : now.way === first ? { column, way: second } : null);
  };
  const text = () => [
    table.columns.map((c, n) => (units(n) ? `${c} (${units(n)})` : c)).join("\t"),
    ...rows.map((r) => r.map((v, n) => forSheet(v, units(n))).join("\t")),
  ].join("\n");

  const line = (row: Value[], n: number, windowed: boolean) => (
    <tr key={n} aria-rowindex={windowed ? n + 2 : undefined}>
      {columns.map((c, k) => {
        const cell = <Cell value={row[k]} name={c.name} unit={units(k)} market={inMarket < 0 ? market : String(row[inMarket])} />;
        const looks = [c.numeric && "n", c.long && styles.long, c.day && styles.day].filter(Boolean).join(" ") || undefined;
        return k === 0 && !c.numeric ? <th scope="row" key={k} className={looks}>{cell}</th> : <td key={k} className={looks}>{cell}</td>;
      })}
    </tr>
  );
  const head = (
    <thead>
      <tr>
        {columns.map((c, n) => (
          <th scope="col" key={n} className={c.numeric ? "n" : undefined} aria-sort={sort?.column === n ? sort.way : undefined}>
            <button type="button" className="sort" onClick={() => press(n)}>{c.name || <span className="sr">Column {n + 1}</span>}<Icon name="down" /></button>
          </th>
        ))}
      </tr>
    </thead>
  );

  return (
    <div className={`stack ${styles.table}`}>
      <div className="head">
        <Heading id={title}>{table.title}</Heading>
        <div className="row">
          {known !== "ok" && <KnownChip known={known} />}
          {table.rows.length > 1 && <Copy text={text} what="Copy figures" />}
        </div>
      </div>
      {table.rows.length > FRAMED && (
        <div className={styles.search}>
          <Icon name="search" />
          <input className="input" type="search" value={asked} onChange={(e) => setAsked(e.target.value)} aria-label={`Find in ${table.title}`} placeholder={`Find in ${figure(table.rows.length, "rows")}`} />
          <span className="small quiet" role="status">{asked.trim() && `${figure(rows.length)} of ${figure(table.rows.length)}`}</span>
        </div>
      )}
      <Frame rows={rows} titleId={title} head={head} line={line} framed={table.rows.length > FRAMED} narrow={columns.length <= 3} width={columns.length} />
    </div>
  );
}

function Frame({ rows, titleId, head, line, framed, narrow, width }: {
  rows: Value[][]; titleId: string; head: ReactNode; framed: boolean; narrow: boolean; width: number;
  line: (row: Value[], n: number, windowed: boolean) => ReactNode;
}) {
  const windowed = rows.length > WINDOWED;
  const [seen, setSeen] = useState({ top: 0, height: 560, row: 32 });
  const asking = useRef(0);
  const measure = useCallback((frame: HTMLDivElement) => {
    const row = frame.querySelector<HTMLElement>("tbody tr[aria-rowindex]")?.offsetHeight || 32;
    setSeen((now) => {
      const next = { top: frame.scrollTop, height: frame.clientHeight || 560, row };
      return next.top === now.top && next.height === now.height && next.row === now.row ? now : next;
    });
  }, []);
  const scrolled = (event: UIEvent<HTMLDivElement>) => {
    const frame = event.currentTarget;
    cancelAnimationFrame(asking.current);
    asking.current = requestAnimationFrame(() => measure(frame));
  };
  // A search or another order can leave fewer rows than the frame was scrolled by.
  const from = windowed ? Math.max(0, Math.min(Math.floor(seen.top / seen.row) - SPARE, rows.length - SPARE)) : 0;
  const to = windowed ? Math.min(rows.length, from + Math.ceil(seen.height / seen.row) + 2 * SPARE) : rows.length;
  const looks = ["t-wrap", framed && styles.framed, windowed && styles.windowed, narrow && styles.narrow].filter(Boolean).join(" ");
  return (
    <div className={looks} tabIndex={0} role="region" aria-labelledby={titleId} onScroll={windowed ? scrolled : undefined} ref={(frame) => { if (frame && windowed) measure(frame); }}>
      <table className="t" aria-labelledby={titleId} aria-rowcount={windowed ? rows.length + 1 : undefined}>
        {head}
        <tbody>
          {from > 0 && <Gap rows={from} height={seen.row} width={width} />}
          {rows.slice(from, to).map((r, n) => line(r, from + n, windowed))}
          {to < rows.length && <Gap rows={rows.length - to} height={seen.row} width={width} />}
          {rows.length === 0 && <tr><td colSpan={width} className="quiet">No row holds that.</td></tr>}
        </tbody>
      </table>
    </div>
  );
}

/** Holds the place of rows that are not in sight. The height is an attribute of a drawing, because
 *  the content policy allows no style in the page. */
function Gap({ rows, height, width }: { rows: number; height: number; width: number }) {
  return <tr aria-hidden="true" className={styles.gap}><td colSpan={width}><svg width="1" height={rows * height} /></td></tr>;
}

export function KnownChip({ known }: { known: Exclude<Known, "ok"> }) {
  return <span className="chip doubt"><Icon name={known === "stale" ? "clock" : "broken"} />{known === "stale" ? "Old figures" : "Partial"}</span>;
}

/** What is not known goes to the end, whichever way the rest is sorted. */
function compare(a: Value | undefined, b: Value | undefined, way: Way): number {
  const none = (v: Value | undefined) => v === null || v === undefined || v === "";
  if (none(a) || none(b)) return Number(none(a)) - Number(none(b));
  const found = isNumber(a) && isNumber(b)
    ? Number(a) - Number(b)
    : String(a).localeCompare(String(b), "en", { numeric: true, sensitivity: "base" });
  return way === "ascending" ? found : -found;
}
