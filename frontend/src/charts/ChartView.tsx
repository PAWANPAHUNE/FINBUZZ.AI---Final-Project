import { lazy, Suspense } from "react";
import type { Chart, Known } from "../api/types";
import styles from "./charts.module.css";

export interface ChartViewProps {
  chart: Chart;
  /** The state of the answer it belongs to: partial and old figures say so on the chart. */
  known?: Known;
  /** Charts with the same word share the line of reading and the period. */
  group?: string;
  level?: "h2" | "h3" | "h4";
  /** It stands in a room with a height of its own, and the drawing takes what its words leave. */
  fits?: boolean;
}

// The charts are loaded with the first page that shows one.
const Drawing = lazy(() => import("./Drawing"));

/** Any chart of an answer, with exactly its figures as a table one press away. */
export function ChartView(props: ChartViewProps) {
  return (
    <Suspense fallback={<div className={styles.waiting} role="status"><span className="quiet small">Drawing the chart</span></div>}>
      <Drawing {...props} />
    </Suspense>
  );
}
