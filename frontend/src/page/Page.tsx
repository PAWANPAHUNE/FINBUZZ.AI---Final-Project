import { Children, useId, type FormEvent, type ReactNode } from "react";
import { Link } from "react-router";
import type { Answer, Effort, Known, Task } from "../api/types";
import { day } from "../lib/figures";
import { Icon } from "../lib/Icon";
import { readOf } from "../lib/sources";
import { Core } from "../metal/Core";
import { Main, type Doing } from "../metal/Main";
import { useMood } from "../metal/Room";
import { useTitle } from "../shell/Sheet";
import styles from "./page.module.css";

/* Every feature has one logic, so nobody learns a page twice:
   the question, what you give, run, the answer in one sentence, its picture, what to do next, how
   the agents did it. The parts below are that logic. The picture is the feature's own. */

/** The whole page. `question` is its title, a plain question. `mood`: -1 for a falling day, 1 for a
 *  rising one; the light of the room follows it. `close`: the question stands in one line at the left,
 *  over its picture, so that the picture gets the room. `says`: the answer in one sentence, under it. */
export function Page({ question, says, lead, title, mood, close, children }: {
  question: string; says?: ReactNode; lead?: ReactNode; title?: string; mood?: number; close?: boolean; children: ReactNode;
}) {
  useTitle(title ?? question);
  useMood(mood);
  return (
    <article className={`${styles.page} ${close ? styles.close : ""}`}>
      <header className={styles.head}>
        <h1><Focus>{question}</Focus></h1>
        {says && <p className={`${styles.verdict} arrive`} style={{ "--n": 4 }} aria-live="polite">{says}</p>}
        {lead && <div className={`${styles.lead} arrive`} style={{ "--n": 5 }}>{lead}</div>}
      </header>
      {children}
    </article>
  );
}

/** Words that come into focus, one after another, once. A screen reader hears one sentence. */
export function Focus({ children }: { children: string }) {
  return (
    <>
      <span className="sr">{children}</span>
      <span className="into-focus" aria-hidden="true">{children.split(" ").map((word, n) => <span key={n} style={{ "--n": Math.min(n, 9) }}>{word}{" "}</span>)}</span>
    </>
  );
}

/** What the person gives, with an example filled in, and the one main action. `more`: everything that
 *  most people leave as it is. `sum`: a line beside the button, such as what will happen. */
export function Give({ onRun, button, doing = "rests", works, error, sum, more, moreName = "More", children, wide }: {
  onRun: () => void; button: string; doing?: Doing; works?: string; error?: Error | null; sum?: ReactNode;
  more?: ReactNode; moreName?: string; children?: ReactNode; wide?: boolean;
}) {
  const send = (event: FormEvent) => {
    event.preventDefault();
    if (doing !== "works") onRun();
  };
  return (
    <form className={`slab over arrive ${styles.give} ${wide ? styles.wide : ""}`} style={{ "--n": 6 }} onSubmit={send} noValidate>
      {Children.count(children) > 0 && <div className={styles.fields}>{children}</div>}
      {more && <details className="fold"><summary>{moreName}<Icon name="open" /></summary><div className={styles.fields}>{more}</div></details>}
      {error && <p className="fault" role="alert"><Icon name="alert" />{error.message}</p>}
      <div className={styles.press}>
        <div className={styles.sum}>{sum}</div>
        <Main type="submit" doing={doing === "done" ? "rests" : doing} works={works}>{button}</Main>
      </div>
    </form>
  );
}

/** One field: a label above, one line of help below. */
export function Field({ label, help, children }: { label: string; help?: ReactNode; children: (named: { id: string; "aria-describedby"?: string }) => ReactNode }) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children({ id, ...(help ? { "aria-describedby": `${id}-help` } : {}) })}
      {help && <span className="help" id={`${id}-help`}>{help}</span>}
    </div>
  );
}

const KNOWN: Record<Known, string> = { ok: "", partial: "Something is missing in this. See the sources", stale: "Older figures than usual. See the sources" };
const MADE_UP = ["synthetic", "fixture"];

/** The answer in one sentence, and one press away: where it comes from and how well it is known. */
export function Says({ children, answer, provenance }: { children: ReactNode; answer?: Answer | null; provenance?: string | undefined }) {
  const sources = readOf(answer?.sources ?? []);
  return (
    <section className={styles.says} aria-label="Answer">
      <p className={styles.sentence}>{children}</p>
      {answer && (
        <details className={styles.from}>
          <summary>
            {answer.status !== "ok" && <span className="chip doubt"><Icon name="alert" />{KNOWN[answer.status]}</span>}
            {provenance && MADE_UP.includes(provenance) && <span className="chip made-up">Made-up data</span>}
            <span>{answer.as_of ? `As of ${day(answer.as_of)}` : "The day is not known"}{sources.length > 0 && `, from ${named(sources.map((s) => s.name))}`}</span>
            <Icon name="open" />
          </summary>
          <div className="arrive">
            <ul>{sources.map((s) => <li key={`${s.name} ${s.what}`}><b>{s.name}</b>: {s.what}, {day(s.at)}</li>)}</ul>
            {answer.notes.length > 0 && <ul>{answer.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
          </div>
        </details>
      )}
    </section>
  );
}
const named = (all: string[]) => {
  const names = [...new Set(all)];
  return names.length > 2 ? `${names.slice(0, 2).join(", ")} and ${names.length - 2} more` : names.join(" and ");
};

/** The place of the feature's own picture: wide, without a box, in the light of the room. */
export function Picture({ label, children }: { label: string; children: ReactNode }) {
  return <figure className={`${styles.picture} arrive`} aria-label={label}>{children}</figure>;
}

/** Everything else that the answer holds, folded: tables, further figures. */
export function Rest({ name, children, open }: { name: string; children: ReactNode; open?: boolean }) {
  return <details className={`fold ${styles.rest}`} open={open || undefined}><summary>{name}<Icon name="open" /></summary><div>{children}</div></details>;
}

export interface NextStep {
  /** What it does, as a person would say it: "Ask what protection costs". */
  name: string;
  why: string;
  to: string;
  state?: unknown;
}

/** What to do next: two or three steps that carry the result along, and the same thing given to an
 *  agent. `job` is written out in plain words; the Gym opens with it filled in, nothing starts. */
export function Next({ steps, job, onExplain, explaining }: {
  steps: NextStep[]; job?: Pick<Task, "task"> & { agent?: string; effort?: Effort }; onExplain?: () => void; explaining?: boolean;
}) {
  return (
    <section className={styles.next} aria-label="What to do next">
      <div>
        <h2>What to do next</h2>
        <ul>{steps.map((s) => <li key={s.name}><Link to={s.to} state={s.state} viewTransition><b>{s.name}</b><span>{s.why}</span><Icon name="right" /></Link></li>)}</ul>
      </div>
      {(job || onExplain) && (
        <aside className={`slab ${styles.agent}`}>
          <Core size={104} state={explaining ? "thinks" : "rests"} />
          <div>
            {job && <><h3>Give this to an agent</h3><p className="quiet">“{job.task}”</p></>}
            <div className="row">
              {job && <Link className="button second" to="/app/agents" state={{ again: job }} viewTransition>Open it in the Agent Gym</Link>}
              {onExplain && <button type="button" className={`button second ${explaining ? "is-at-work" : ""}`} disabled={explaining} onClick={onExplain}>{explaining ? "Writing it down" : "Explain this to me"}</button>}
            </div>
          </div>
        </aside>
      )}
    </section>
  );
}
