import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { api } from "../api/client";
import type { Value } from "../api/types";
import { answerOf } from "../lib/answer";
import { change, day, direction, figure, money, percent } from "../lib/figures";
import { Icon } from "../lib/Icon";
import { Counted } from "../shell/Counted";
import { useRelief } from "../tour/api";
import type { ReliefData } from "../tour/field";
import { AboutRelief } from "../tour/Relief";
import { useAsked } from "./asked";
import { coinOf, factOf, tablesOf, words } from "./cells";
import { areOwn, halves, limitsOf, standing } from "./Limits";
import type { Place } from "./types";
import styles from "./workspaces.module.css";

const TODAY = "Your portfolios today", MOST_IN_SHARES = "Most in shares";

/** The day in five figures beside the land. Each is the way to the page that has the rest. */
export function AtAGlance({ place }: { place: Place }) {
  const { data: relief } = useRelief();
  const ends = relief && endsOf(relief);
  return (
    <>
      <h2 className={styles.glanceName}>The day at a glance</h2>
      <ul className={styles.atAGlance}>
        <Owned place={place} />
        {ends && (["Strongest sector", "Weakest sector"] as const).map((what, n) => {
          const { name, symbol, ahead } = ends[n]!;
          return (
            <One key={what} what={what} to={`/app/research/sectors?sector=${encodeURIComponent(symbol)}`}
              under={<span className={`n ${toneOf(ahead)}`}>{change(ahead, "%")} against the Nifty 50</span>}>{name}</One>
          );
        })}
        <Market />
        <Waits />
      </ul>
      <details className="fold">
        <summary>How to read the land<Icon name="open" /></summary>
        <div className={styles.from}><AboutRelief /></div>
      </details>
    </>
  );
}

function One({ what, to, under, children }: { what: string; to: string; under?: ReactNode; children: ReactNode }) {
  return <li><Link to={to} viewTransition><span>{what}</span><b>{children}</b>{under && <span>{under}</span>}</Link></li>;
}

const toneOf = (moved: Value | undefined) => ["loss", "", "gain"][direction(moved) + 1];

/** The highest and the lowest sector of the newest week. */
export function endsOf(data: ReliefData): { name: string; symbol: string; ahead: number }[] | null {
  const now = data.sectors.flatMap(({ name, symbol, ahead }) => { const last = ahead.at(-1); return last == null ? [] : [{ name, symbol, ahead: last }]; }).sort((a, b) => b.ahead - a.ahead);
  return now.length > 1 ? [now[0]!, now.at(-1)!] : null;
}

/** What the person owns, how it moved, and whether a limit is broken. */
function Owned({ place }: { place: Place }) {
  const { run } = useAsked(place.portfolio ? { capability: "report.daily", given: {} } : null);
  const health = useAsked(place.portfolio ? { capability: "portfolio.health", given: { portfolio: place.portfolio } } : null);
  if (!place.portfolio) return place.reading || place.lost ? null : <One what="What you own" to="/app/c/portfolio.save">Nothing saved yet</One>;
  const answer = run && answerOf(run), state = health.run && answerOf(health.run);
  const rows = answer ? answer.tables.filter((t) => t.title === TODAY).flatMap((t, n) => tablesOf(answer, TODAY)[n]!.map((row) => ({ row, coin: coinOf(t.units[t.columns.indexOf("Value")] === "USD" ? "US" : "IN") }))) : [];
  const mine = rows.find(({ row }) => row.Portfolio === place.portfolio) ?? rows[0];
  const limits = limitsOf(state), first = limits[0], broken = limits.filter((l) => l.status === "broken").length, own = areOwn(state);
  const moved = mine?.row["Change since the close before"];
  const known = answer && answer.status !== "ok" ? answer.status : "";
  return (
    <>
      {mine && (
        <One what={`${words(mine.row.Portfolio)}, what you own`} to="/app/portfolio"
          under={moved != null && <span className={`n ${toneOf(moved)}`}>{change(moved, mine.coin)} since the close before</span>}>
          <span className={`n ${known}`}><Counted value={mine.row.Value as string} show={(v) => money(v, mine.coin)} /></span>
        </One>
      )}
      {first && (
        <One what={own ? "Your limits" : "Limits many people use"} to="/app/portfolio" under={broken > 0 && `${halves(first)[0]}: ${standing(first).replace(/^The/, "the")}, allowed ${halves(first)[1]}`}>
          {broken ? <span className={own ? "loss" : "doubt"}>{figure(broken)} of {figure(limits.length)} not kept</span> : `All ${figure(limits.length)} kept`}
        </One>
      )}
    </>
  );
}

function Market() {
  const { run } = useAsked({ capability: "market.regime_daily", given: {} });
  const answer = run && answerOf(run), most = factOf(answer, MOST_IN_SHARES);
  if (!answer || !most || most.value === null) return null;
  return <One what="State of the market" to="/app/research/market" under={answer.as_of && `by the rules for ${day(answer.as_of)}`}>At most {most.unit === "%" ? percent(most.value) : figure(most.value, most.unit)} in shares</One>;
}

function Waits() {
  const { data } = useQuery({ queryKey: ["approvals"], queryFn: api.approvals });
  if (!data?.length) return null;
  return <One what="Waits for your yes" to="/app/approvals"><span className="yours"><Counted value={data.length} show={(v) => figure(v)} /></span></One>;
}
