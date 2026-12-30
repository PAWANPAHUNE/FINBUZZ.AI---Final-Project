import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link } from "react-router";
import { api } from "../api/client";
import { figure } from "../lib/figures";
import { Icon } from "../lib/Icon";
import { Empty, Failed, Loading } from "../lib/States";
import { useUrlState } from "../lib/useUrlState";
import styles from "./tour.module.css";
import { fitting, MOMENTS, waysOf, type Way } from "./wants";

const WRITTEN_AFTER_MS = 250;

/** What a person wants, in their own words: what they typed, and the box for it. */
export function useWant(): [string, ReactNode] {
  const [kept, keep] = useUrlState("want");
  const [asked, setAsked] = useState(kept);
  // Into the address a moment after the last letter: at once it would lose letters of a fast hand.
  useEffect(() => {
    if (asked === kept) return;
    const later = setTimeout(() => keep(asked), WRITTEN_AFTER_MS);
    return () => clearTimeout(later);
  }, [asked, kept, keep]);
  return [asked.trim(), (
    <label className={styles.look}>
      <span className="sr">What do you want to do?</span>
      <Icon name="search" />
      <input className="input" type="search" placeholder="Can I afford this trade?" value={asked} onChange={(e) => setAsked(e.target.value)} />
    </label>
  )];
}

function useWays() {
  const { data, error, refetch } = useQuery({ queryKey: ["services"], queryFn: api.services });
  const held = useMemo(() => waysOf(MOMENTS, data ?? []), [data]);
  return { held, waits: error ? <Failed error={error} again={() => void refetch()} /> : !data ? <Loading what="Reading the services" /> : null };
}

/** From these words to the services that do it. */
export function Found({ asked }: { asked: string }) {
  const { held, waits } = useWays();
  const found = useMemo(() => fitting(asked, held), [asked, held]);
  if (waits) return waits;
  return (
    <section className={`slab ${styles.found}`} aria-label="What does this">
      <p className="sr" role="status">{found.length ? `${figure(found.length)} ways` : "Nothing fits these words"}</p>
      {found.length > 0 ? <List ways={found} /> : (
        <Empty title="Nothing fits these words.">
          <p>Try one word, such as “tax” or “gold”. Or <Link to="/app/ask" viewTransition>ask in your own words</Link>.</p>
        </Empty>
      )}
    </section>
  );
}

/** Every service, under the moment in which one wants it. */
export function Subjects() {
  const { held, waits } = useWays();
  return waits ?? (
    <div className={styles.moments}>
      {held.map((m) => (
        <details className={`fold ${styles.moment}`} key={m.moment}>
          <summary>{m.moment}<Icon name="open" /></summary>
          <List ways={m.ways} />
        </details>
      ))}
    </div>
  );
}

function List({ ways }: { ways: Way[] }) {
  return (
    <ul className={styles.ways}>
      {ways.map((w) => (
        <li key={w.want}>
          <span>{w.want}</span>
          <span className={styles.does}>{w.does.map((c) => <Link key={c.id} to={`/app/c/${c.id}`} title={c.does} viewTransition>{c.title}</Link>)}</span>
        </li>
      ))}
    </ul>
  );
}
