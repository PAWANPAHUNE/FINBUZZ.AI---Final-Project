import { Link } from "react-router";
import type { Panel, Place } from "./types";
import styles from "./workspaces.module.css";

/* What the page "Memory" (src/harness) shows one press away. */

/** The six kinds a person writes, as `memory.save` names them, and the two that Finbuzz keeps itself. */
const KINDS: { name: string; holds: string; where: string; to?: string; way?: string }[] = [
  { name: "Fact", holds: "Something true about a company, a person or a rule", where: "yours" },
  { name: "Goal, limit or preference", holds: "What you want, and what you never want", where: "yours" },
  { name: "Lesson", holds: "What a trade or a mistake taught you", where: "yours" },
  { name: "Way of working", holds: "How you like a thing to be done", where: "yours" },
  { name: "Event", holds: "What happened, with its day", where: "yours" },
  { name: "True for a time", holds: "A fact that ends, with the day until which it holds", where: "yours" },
  { name: "The work of now", holds: "What a question or a task found on the way", where: "Finbuzz", to: "/app/harness/runs", way: "See the runs" },
  { name: "How Finbuzz got better", holds: "Changes to its own instructions, and the lessons of them", where: "Finbuzz", to: "/app/harness/improvement", way: "See the changes" },
];

export function Eight() {
  return (
    <section aria-label="Eight kinds of memory" className={styles.panel}>
      <h2>Eight kinds of memory</h2>
      <div className="t-wrap" tabIndex={0} role="region" aria-label="Eight kinds of memory">
        <table className="t" aria-label="Eight kinds of memory">
          <thead><tr><th scope="col">Kind</th><th scope="col">What it holds</th><th scope="col">Written by</th><th scope="col">Go to</th></tr></thead>
          <tbody>
            {KINDS.map((k) => (
              <tr key={k.name}>
                <th scope="row">{k.name}</th><td>{k.holds}</td>
                <td>{k.where === "yours" ? <span className="yours">you</span> : k.where}</td>
                <td><Link to={k.to ?? "/app/c/memory.save"} viewTransition>{k.way ?? "Write one"}<span className="sr">: {k.name}</span></Link></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export const QUALITY: Panel = {
  capability: "memory.quality", title: "How well the search finds", given: () => ({}), show: ["headline", "facts"], refresh: 7 * 86400,
  only: ["Right note among the first five", "Says so when no note answers", "Says so although a note does", "Notes searched"],
  about: "Measured on made-up notes and questions. Your own notes are neither used nor changed.",
};

const CARE = [
  { to: "/app/c/memory.tidy", name: "Tidy", says: "Joins exact repeats and lists notes that contradict each other" },
  { to: "/app/c/memory.correct", name: "Correct a note", says: "The old version is kept" },
  { to: "/app/c/memory.link", name: "Link two names", says: "How a person, a company or an event relates to another" },
  { to: "/app/c/memory.sync", name: "Sync with Obsidian", says: "Only what you let through leaves Finbuzz" },
  { to: "/app/c/memory.export", name: "Export", says: "One file on this Mac with your notes" },
];

export function Care({ place: _ }: { place: Place }) {
  return (
    <section aria-label="Look after it" className={styles.panel}>
      <h2>Look after it</h2>
      <ul className="lines">{CARE.map((c) => <li key={c.to}><Link className="line" to={c.to} viewTransition><span /><span><strong>{c.name}</strong><br /><span className="quiet">{c.says}</span></span><span /></Link></li>)}</ul>
    </section>
  );
}
