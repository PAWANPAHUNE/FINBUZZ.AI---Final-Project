import { useMemo, type ReactNode } from "react";
import { Link } from "react-router";
import type { RunLine } from "../api/types";
import { isOpen } from "../lib/answer";
import { day, time } from "../lib/figures";
import { Icon } from "../lib/Icon";
import { KIND, pageOf, signOf } from "./RunLines";
import { took } from "./story";
import type { Tried } from "./tries";
import styles from "./ran.module.css";

/** What ran, by days, the newest first. The silver line of each is as long as its work took, beside
 *  the longest of them; one that failed has a broken line and says why. */
export function Ran({ runs, kinds }: { runs: RunLine[]; kinds?: boolean }) {
  const days = useMemo(() => {
    const by = new Map<string, RunLine[]>();
    for (const r of runs) { const on = day(r.created_at); by.set(on, [...(by.get(on) ?? []), r]); }
    return [...by];
  }, [runs]);
  const longest = Math.max(1, ...runs.map((r) => Number(r.seconds ?? 0))), now = day(new Date().toISOString());
  return (
    <div className={`${styles.ran} arrive`} style={{ "--n": 6 }}>
      {days.map(([on, those]) => (
        <section key={on} aria-label={on}>
          <h2>{on === now ? "Today" : on}</h2>
          <ul>{those.map((r) => <Line key={r.id} run={r} longest={longest} kind={!!kinds} />)}</ul>
        </section>
      ))}
    </div>
  );
}

/** The jobs of a person: each once, with the other times that it was given. */
export function Tries({ jobs }: { jobs: Tried[] }) {
  const longest = Math.max(1, ...jobs.map((j) => Number(j.run.seconds ?? 0)));
  return (
    <div className={`${styles.ran} arrive`} style={{ "--n": 6 }}>
      <ul>
        {jobs.map(({ run, others, name }) => (
          <Line key={run.id} run={run} name={name} longest={longest} kind={false} at={when(run.created_at)}>
            {others.length > 0 && <p className={styles.tries}>Also given {others.map((r) => <Link key={r.id} to={pageOf(r)} viewTransition>{when(r.created_at)}</Link>)}</p>}
          </Line>
        ))}
      </ul>
    </div>
  );
}
const when = (at: string) => (day(at) === day(new Date().toISOString()) ? time(at) : `${day(at).replace(/ \d{4}$/, "")}, ${time(at)}`);

/** The same runs as one row of silver, the newest at the right: how long each took, and which failed.
 *  A picture beside the list, so the keyboard goes on to the list. */
export function Pulse({ runs }: { runs: RunLine[] }) {
  const longest = Math.max(1, ...runs.map((r) => Number(r.seconds ?? 0))), first = runs.at(-1), last = runs[0];
  return (
    <figure className={`${styles.pulse} arrive`} style={{ "--n": 5 }} aria-label="How long each took, the newest at the right">
      <div aria-hidden="true">
        {[...runs].reverse().map((r) => (
          <Link key={r.id} to={pageOf(r)} tabIndex={-1} viewTransition title={`${r.title}, ${isOpen(r) || !r.seconds ? r.state.toLowerCase() : took(Number(r.seconds) * 1000)}`}>
            <i data-is={isOpen(r) ? "open" : r.status === "failed" ? "failed" : r.status === "cancelled" ? "stopped" : "done"} style={{ "--long": Math.max(0.05, Math.sqrt(Number(r.seconds ?? 0) / longest)) }} />
          </Link>
        ))}
      </div>
      {first && last && <figcaption><span>{day(first.created_at)}, {time(first.created_at)}</span><span>The longest took {took(longest * 1000)}</span><span>{time(last.created_at)}</span></figcaption>}
    </figure>
  );
}

/** What is saved with these names a variable, which says nothing to a person. */
const NO_MODEL = /^provider:(?:bad_key|locked)$/;

function Line({ run: r, longest, kind, name = r.title, at = time(r.created_at), children }: { run: RunLine; longest: number; kind: boolean; name?: string; at?: string; children?: ReactNode }) {
  const { icon, look } = signOf(r), seconds = Number(r.seconds ?? 0), open = isOpen(r);
  const says = [kind && KIND[r.kind], open || (r.status === "done" && r.has_answer) ? "" : r.state, r.status !== "done" ? NO_MODEL.test(r.reason_code) ? "No AI model could be asked" : r.reason : ""].filter(Boolean).join(". ");
  return (
    <li>
      <Link to={pageOf(r)} viewTransition data-open={open ? "" : undefined}>
        <span className={look || undefined}><Icon name={icon} /></span>
        <span><b>{name}</b>{says && <small>{says}</small>}</span>
        <i aria-hidden="true" data-broken={r.status === "failed" || r.status === "cancelled" ? "" : undefined} style={{ "--long": Math.max(0.02, Math.sqrt(seconds / longest)) }} />
        <span className={styles.took}>{open ? r.state.toLowerCase() : seconds ? took(seconds * 1000) : ""}</span>
        <span className={styles.at}>{at}</span>
      </Link>
      {children}
    </li>
  );
}
