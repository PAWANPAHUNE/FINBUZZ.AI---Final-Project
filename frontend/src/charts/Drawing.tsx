import { lazy, Suspense, useCallback, useId, useMemo, useState } from "react";
import type { Known } from "../api/types";
import { AnswerTable, KnownChip } from "../capability/AnswerTable";
import { Icon } from "../lib/Icon";
import styles from "./charts.module.css";
import type { ChartViewProps } from "./ChartView";
import { Heat, Pie, Swatch } from "./Parts";
import { Plot } from "./Plot";
import { isFall, isPrice, read as readChart, type Read } from "./read";

// Only the charts over time need lightweight-charts, so only they load it.
const TimeChart = lazy(() => import("./TimeChart"));

/** One chart: its name, its key, the drawing, the line of reading, and its figures as a table. */
export default function Drawing({ chart, known = "ok", group, level: Heading = "h3", fits = false }: ChartViewProps) {
  const read = useMemo(() => readChart(chart), [chart]);
  const [held, setAt] = useState<number | null>(null);
  const at = held !== null && held < read.x.length ? held : null;
  const [failed, setFailed] = useState(false);
  const title = useId();
  const onRead = useCallback((n: number | null) => setAt(n), []);
  const drawn = failed ? "none" : read.drawn;
  const rest = drawn === "time" ? read.say(read.x.length - 1) : "Point at the chart, or read it with the arrow keys.";
  const hasTable = read.table.rows.length > 0 && drawn !== "heat";
  return (
    <figure className={`chart ${styles.chart} ${fits ? styles.fits : ""}`} aria-labelledby={title}>
      <figcaption>
        <Heading id={title} className="as-h3">{chart.title}</Heading>
        <span className="row"><Key read={read} drawn={drawn} />{known !== "ok" && <KnownChip known={known as Exclude<Known, "ok">} />}</span>
      </figcaption>
      {drawn === "time" && <Suspense fallback={<Waiting tall={!!read.candles} />}><TimeChart read={read} group={group} onRead={onRead} onFail={() => setFailed(true)} /></Suspense>}
      {(drawn === "bars" || drawn === "plot") && <Plot read={read} at={at} onRead={onRead} fits={fits} />}
      {drawn === "pie" && <Pie read={read} at={at} onRead={onRead} />}
      {drawn === "heat" && <Heat read={read} titleId={title} />}
      {drawn !== "none" && drawn !== "heat" && (
        <div className={styles.under}>
          <p className={`read-out ${at === null && drawn !== "time" ? "quiet" : ""}`}>{at === null ? rest : read.say(at)}</p>
          {/* The licence asks for this notice and this link. The library's own mark needs a <style>, which our content policy refuses. */}
          {drawn === "time" && <p className={`quiet ${styles.credit}`}><a href="https://www.tradingview.com/" target="_blank" rel="noopener noreferrer">TradingView Lightweight Charts™</a> © 2026 TradingView, Inc.</p>}
        </div>
      )}
      {failed && <p>This browser could not draw the chart. Its figures stand below.</p>}
      {read.notes.map((n) => <p className="small quiet" key={n}>{n}</p>)}
      {hasTable && <Figures read={read} known={known} open={drawn === "none"} />}
    </figure>
  );
}

export function Waiting({ tall }: { tall?: boolean }) {
  return <div className={`${styles.waiting} ${tall ? styles.tall : ""}`} role="status"><span className="quiet small">Drawing the chart</span></div>;
}

/** The table is made when it is opened: 2,500 days are many rows. */
function Figures({ read, known, open: first }: { read: Read; known: Known; open: boolean }) {
  const [open, setOpen] = useState(first);
  return (
    <details className="fold" open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>Figures<Icon name="open" /></summary>
      {open && <AnswerTable table={read.table} known={known} level="h4" />}
    </details>
  );
}

function Key({ read, drawn }: { read: Read; drawn: string }) {
  const { rows, marks, candles } = read;
  if (drawn === "none" || drawn === "pie" || drawn === "heat") return null;
  const single = read.kind === "scatter" && rows.every((r) => r.values.filter((v) => v !== null).length === 1);
  const signs = drawn === "bars" || isFall(read) || isPrice(read);
  return (
    <>
      {candles && <>
        <span className="key"><svg className="plot" width="20" height="12" viewBox="0 0 20 12" aria-hidden="true"><path className="up" d="M10 0V12" /><rect className="up" x="7" y="2.5" width="6" height="7" /></svg>closed higher</span>
        <span className="key"><svg className="plot" width="20" height="12" viewBox="0 0 20 12" aria-hidden="true"><path className="down" d="M10 0V12" /><rect className="down" x="7" y="2.5" width="6" height="7" /></svg>closed lower</span>
      </>}
      {(candles || (rows.length > 1 && !single)) && rows.map((r, n) => <span className="key" key={r.name}><Swatch row={candles ? n + 1 : n} square={signs && !candles} />{r.name}</span>)}
      {marks.some((m) => m.yours) && <span className={`key ${styles.mine}`}><Icon name="yours" />yours</span>}
    </>
  );
}
