import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { Link } from "react-router";
import { api } from "../api/client";
import type { Chart, Fact } from "../api/types";
import { Facts } from "../capability/AnswerView";
import { ChartView } from "../charts/ChartView";
import { answerOf } from "../lib/answer";
import { Band } from "../lib/States";
import { useRelief } from "./api";
import { ROTATION } from "./Relief";
import styles from "./tour.module.css";

const ROWS = "Sectors, strongest of three months first";

/** The sector that was chosen on the relief: its 26 figures as a line, and its row of the answer. */
export function Sector({ symbol }: { symbol: string }) {
  const { data } = useRelief();
  const place = useRef<HTMLElement>(null);
  const known = !!data?.sectors.length;
  useEffect(() => {
    if (!known) return;
    place.current?.focus({ preventScroll: true });
  }, [symbol, known]);
  const run = useQuery({ queryKey: ["run", data?.run], queryFn: () => api.run(data!.run!), enabled: !!data?.run, staleTime: Infinity });
  if (!data || !known) return null;
  const sector = data.sectors.find((s) => s.symbol === symbol);
  if (!sector) return <Band tone="doubt"><p>There is no sector with the sign {symbol.slice(0, 40)} in these figures. Choose one in the picture.</p></Band>;
  const chart: Chart = { title: `${sector.name} against the Nifty 50, week by week`, kind: "line", x: data.weeks, series: { [sector.name]: sector.ahead }, unit: "%", marks: [] };
  const answer = run.data && answerOf(run.data);
  const table = answer?.tables.find((t) => t.title === ROWS), row = table?.rows.find((r) => r.includes(sector.name));
  const facts: Fact[] = table && row ? table.columns.flatMap((label, n) => (row[n] === sector.name || row[n] === null || row[n] === undefined ? [] : [{ label, value: row[n]!, unit: table.units[n] ?? "", how: "" }])) : [];
  return (
    <section ref={place} tabIndex={-1} className={styles.sector} aria-label={sector.name}>
      {facts.length > 0 && <Facts facts={facts} known={data.status === "stale" ? "stale" : "ok"} />}
      <ChartView chart={chart} known={data.status === "stale" ? "stale" : "ok"} level="h2" />
      <p className="row">
        <Link className="button second" to={`/app/c/data.prices?symbol=${encodeURIComponent(sector.symbol)}`} viewTransition>Its prices</Link>
        <Link className="button bare" to={`/app/c/${ROTATION}?result=${encodeURIComponent(data.run!)}`} viewTransition>The whole answer</Link>
      </p>
    </section>
  );
}
