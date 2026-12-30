import { useQuery } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router";
import { api } from "../api/client";
import type { Answer, Run } from "../api/types";
import { Written } from "../capability/Written";
import { wantsStill } from "../land/view";
import { answerOf, isOpen } from "../lib/answer";
import { day } from "../lib/figures";
import { Icon } from "../lib/Icon";
import { modelName } from "../lib/models";
import { readOf } from "../lib/sources";
import { useRun } from "../lib/useRun";
import { Core } from "../metal/Core";
import type { Job } from "../run/Silver";
import styles from "./feature.module.css";

/* What stands under the picture of a feature. Less on the screen (docs/architecture/less-text.md):
   at most three steps of a few words, the same thing given to an agent, and everything else that
   the answer holds one press away, each under a word that says what one gets. */

export interface Step {
  /** At most six words: "See what protection costs". */
  name: string;
  to?: string;
  /** Instead of `to`: the part behind "More" that it opens, by its name. */
  part?: string;
  /** What the page there takes along. Holdings and amounts go here, never into the address. */
  state?: unknown;
}

export type { Job };

/** What to do next, and one word for all the rest. `job` opens the Agent Gym with the task filled in; nothing starts by itself.
 *  `run` lets a model put this very result into words, where its service offers that. */
export function Steps({ steps, job, run, more }: {
  steps: Step[]; job?: Job | undefined; run?: Run | undefined;
  /** What stands behind the word "More": every other part of the page. */
  more?: Parameters<typeof Behind>[0];
}) {
  const [open, setOpen] = useState(false);
  const [call, setCall] = useState<{ name: string; turn: number }>();
  const show = (name: string) => { setOpen(true); setCall((was) => ({ name, turn: (was?.turn ?? 0) + 1 })); };
  useEffect(() => { if (more?.call) show(more.call.name); }, [more?.call?.turn]);
  const [asked, setAsked] = useState("");
  const services = useQuery({ queryKey: ["services"], queryFn: api.services, staleTime: Infinity });
  const explains = !!run && !!services.data?.some((s) => s.capabilities.some((c) => c.id === run.ref && c.explains));
  const given = run?.input.given as Record<string, unknown> | undefined;
  const [error, setError] = useState("");
  const explain = async () => {
    setError("");
    try {
      setAsked((await api.start(run!.ref, given ?? {}, { explain: true })).id);
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const words = explains && !asked && <button type="button" className={more ? undefined : "button bare"} onClick={() => void explain()}>Explain this to me</button>;
  return (
    <nav className={styles.steps} aria-label="What to do next">
      <ul>
        {steps.slice(0, 3).map((s) => (
          <li key={s.name}>{s.part
            ? <button type="button" className="button second" onClick={() => show(s.part!)}>{s.name}<Icon name="open" /></button>
            : <Link className="button second" to={s.to ?? ""} state={s.state} viewTransition>{s.name}<Icon name="right" /></Link>}</li>
        ))}
        {job && <li><Link className={`button second ${styles.agent}`} to="/app/agents" state={{ again: job }} title={job.task} viewTransition><Core size={40} />Give this to an agent</Link></li>}
        {!more && words && <li>{words}</li>}
        {more && <li><button type="button" className={`button bare ${styles.open}`} aria-expanded={open} onClick={() => setOpen(!open)}>More<Icon name="open" /></button></li>}
      </ul>
      {more && open && <Behind {...more} call={call} first={words} />}
      {error && <p className="fault" role="alert"><Icon name="alert" />{error}</p>}
      {asked && <Explained id={asked} />}
    </nav>
  );
}

/** The result in the words of a model, as they are written. The figures in it come from the answer. */
function Explained({ id }: { id: string }) {
  const { run, text, error } = useRun(id);
  const open = !run || isOpen(run), answer = run && !open ? answerOf(run) : null;
  const says = answer?.text || (open ? text : "");
  return (
    <section className={`slab ${styles.explained}`} aria-label="In plain words">
      <Core size={56} state={error ? "refused" : open ? "thinks" : answer?.text ? "done" : "refused"} label />
      <div aria-live="polite">
        {says ? <Written text={says} /> : <p className="quiet">{error?.message ?? (open ? run?.progress || "A model is reading the result" : answer?.text_note || run?.reason || "No model answered")}</p>}
        {answer?.text && <p className="by">{answer.model && `Written by ${modelName(answer.model)}. `}Every figure was looked up in the result.{answer.qualified === false && " This model has not passed the exam for this work: decide nothing on its words."}</p>}
      </div>
    </section>
  );
}

export interface Part {
  /** What one gets, in a few words: "Every holding", "My limits". */
  name: string;
  /** Drawn only when it is opened. */
  show: () => ReactNode;
}

/** Everything that is true and not first: one press away, one at a time. */
export function Behind({ parts, answer, call, first }: {
  parts: Part[]; answer?: Answer | null | undefined;
  /** Opens a part from elsewhere on the page. A new number each time it is asked for. */
  call?: { name: string; turn: number } | undefined;
  /** A button that stands before the words. */
  first?: ReactNode;
}) {
  const all = [...parts, ...(answer ? [{ name: "Where it comes from", show: () => <From answer={answer} /> }] : [])];
  const [open, setOpen] = useState(-1), id = useId(), panel = useRef<HTMLDivElement>(null);
  const shown = all[open];
  useEffect(() => {
    if (!call) return;
    setOpen(all.findIndex((p) => p.name === call.name));
    // Only once it is there can the page go to it.
    const later = setTimeout(() => { panel.current?.focus({ preventScroll: true }); panel.current?.scrollIntoView({ block: "center" }); }, 60);
    return () => clearTimeout(later);
  }, [call?.turn]);
  // What was pressed answers in sight: under the foot of the screen nobody sees it open.
  useEffect(() => {
    if (open < 0) return;
    const later = setTimeout(() => panel.current?.scrollIntoView({ block: "nearest", behavior: wantsStill() ? "auto" : "smooth" }), 80);
    return () => clearTimeout(later);
  }, [open]);
  return (
    <section className={styles.behind} aria-label="More about this">
      <ul>
        {first && <li>{first}</li>}
        {all.map((p, n) => (
          <li key={p.name}><button type="button" aria-expanded={n === open} aria-controls={id} onClick={() => setOpen(n === open ? -1 : n)}>{p.name}<Icon name="open" /></button></li>
        ))}
      </ul>
      <div id={id} ref={panel} hidden={!shown} tabIndex={-1}>{shown && <div className={`slab ${styles.panel}`} key={open}><h2 className="sr">{shown.name}</h2>{shown.show()}</div>}</div>
    </section>
  );
}

function From({ answer }: { answer: Answer }) {
  const sources = readOf(answer.sources);
  return (
    <div className={styles.from}>
      {answer.as_of && <p>Figures of <b>{day(answer.as_of)}</b>.</p>}
      {sources.length > 0 && <ul className="plain">{sources.map((s) => <li key={`${s.name} ${s.what}`}><b>{s.name}</b>: {s.what}, {day(s.at)}</li>)}</ul>}
      {answer.notes.length > 0 && <ul className="plain">{answer.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
    </div>
  );
}

/** One line that could change a decision, such as "Prices are ten days old". Nothing else. */
export function Warn({ children }: { children: ReactNode }) {
  return <p className={styles.warn}><Icon name="alert" />{children}</p>;
}
