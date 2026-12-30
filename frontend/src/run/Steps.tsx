import { useEffect, useRef, useState, type ReactNode } from "react";
import type { Step } from "../api/types";
import { AnswerView } from "../capability/AnswerView";
import { number } from "../lib/figures";
import { Icon, type IconName } from "../lib/Icon";
import { argumentsOf, flat, held, took, type Line, type Planned } from "./story";
import { useNow } from "./useNow";
import { Values } from "./Values";
import styles from "./run.module.css";

const SAID: Record<Line["state"], { word: string; icon: IconName; look: string }> = {
  done: { word: "done", icon: "check", look: "" },
  failed: { word: "failed", icon: "cross", look: "is-failed" },
  refused: { word: "you said no", icon: "stop", look: styles.quiet! },
  bare: { word: "saved", icon: "kept", look: styles.quiet! },
  skipped: { word: "not done", icon: "broken", look: styles.quiet! },
  now: { word: "now", icon: "clock", look: "is-now" },
};

/** The place of a step that has a mark, for a link to it. */
export const placeOf = (run: string, ref: string) => `step-${run.slice(0, 8)}-${ref.replaceAll(".", "-")}`;

/** `still`: it waits for the person, so nothing moves. */
export interface Now { what: string; since: string; still?: boolean; children?: ReactNode }
/** The step that was jumped to, and the way back. `isThere`: it has the focus; a step inside a
 *  closed one is drawn only after that one was opened. */
export interface Back { ref: string; go: () => void; isThere: { current: boolean } }

/** What the run did, one line each. `now`: what it works on, with the time since `since`. */
export function Steps({ name, run, lines, now, planned = [], back }: {
  name?: string; run: string; lines: Line[]; now?: Now | undefined;
  /** The steps of a workflow that have not begun. */
  planned?: Planned[];
  /** The step that was jumped to, and the way back. */
  back?: Back | undefined;
}) {
  // What works right now stands inside the step it belongs to.
  const inside = now && lines.at(-1)?.state === "now";
  return (
    <ol className={`steps ${styles.steps}`} aria-label={name}>
      {lines.map((line, n) => (
        <Item key={line.key} run={run} line={line} back={back} now={inside && n === lines.length - 1 ? now : undefined} />
      ))}
      {now && !inside && (
        <li className="is-now" aria-current="step">
          <Icon name="clock" />
          <div><span className="sr">now: </span>{now.what}{!now.still && <Bar />}{now.children}</div>
          {now.still ? <span className="took" /> : <SoFar since={now.since} />}
        </li>
      )}
      {planned.map((p) => (
        <li className="is-next" key={p.id}><Icon name="todo" /><div><span className="sr">not started: </span>{p.says}</div><span className="took" /></li>
      ))}
    </ol>
  );
}

const Bar = () => <small className="is-running"><span className="ladder" /></small>;

function SoFar({ since }: { since: string }) {
  const now = useNow(1000);
  const seconds = Math.max(0, Math.floor((now - new Date(since).valueOf()) / 1000));
  return <span className="took">{seconds > 0 && `${seconds < 90 ? `${seconds} s` : `${Math.floor(seconds / 60)} min`} so far`}</span>;
}

function Item({ run, line, now, back }: { run: string; line: Line; now: Now | undefined; back: Back | undefined }) {
  const { word, icon, look } = SAID[line.state];
  const { step } = line;
  const place = useRef<HTMLLIElement>(null);
  const wanted = !!line.ref && back?.ref === line.ref;
  useEffect(() => {
    if (!wanted || !back || back.isThere.current) return;
    back.isThere.current = true;
    place.current?.scrollIntoView({ block: "start" });
    place.current?.focus({ preventScroll: true });
  }, [wanted, back]);
  return (
    <li ref={place} className={look || undefined} aria-current={line.state === "now" ? "step" : undefined} {...(line.ref && { id: placeOf(run, line.ref), tabIndex: -1 })}>
      <Icon name={icon} />
      <div>
        <span className="sr">{word}: </span>
        {line.who && <b>{line.who}: </b>}
        {now && (now.still || line.what === "At work") ? now.what : line.what}
        {line.words && <span className={styles.thought}>{line.words}</span>}
        {line.ref && <> <span className="chip"><span className="sr">result </span>{line.ref}</span></>}
        {line.approved && <small><span className="yours">You said yes to this</span></small>}
        {line.came && <small>{line.state === "failed" ? <span className="loss">{line.came}</span> : line.came}</small>}
        {step?.kind === "model" && <ByModel step={step} />}
        {now && <>{!now.still && <Bar />}{now.children}</>}
        {wanted && <p className={styles.back}><button type="button" className="button second" onClick={back.go}>Back to the answer</button></p>}
      </div>
      {now && !now.still ? <SoFar since={now.since} /> : <span className="took">{step && took(step.ms)}</span>}
      <More run={run} line={line} back={back} />
    </li>
  );
}

const BASIS = { free: "free plan", plan: "your Claude plan", paid: "" };

/** Who wrote it, what it read, and what it cost. */
function ByModel({ step }: { step: Step }) {
  const cost = Number(step.charged_usd) > 0 ? `$${step.charged_usd} charged` : step.basis ? BASIS[step.basis] : "";
  const tokens = step.input_tokens + step.output_tokens;
  return <small>{[step.name, tokens > 0 && number(tokens, "tokens"), cost].filter(Boolean).join(", ")}</small>;
}

const SAID_IN_LINE = ["find", "open", "calculate", "decide"];

/** Everything else that is kept of a step, made only when somebody opens it. */
function More({ run, line, back }: { run: string; line: Line; back: Back | undefined }) {
  const [open, setOpen] = useState(false);
  const { step, kept, inside } = line;
  const fold = useRef<HTMLDetailsElement>(null);
  const wanted = !!back && flat([line]).some((l) => l.ref === back.ref);
  useEffect(() => {
    if (wanted && fold.current) { fold.current.open = true; setOpen(true); }
  }, [wanted, back]);
  const reads = inside.filter((l) => l.step?.name !== "asked you");
  if (!step) return reads.length ? <div className={styles.more}><Steps run={run} lines={reads} back={back} /></div> : null;
  // Of these the line itself says everything that was asked.
  const given = step.kind === "tool" && !SAID_IN_LINE.includes(step.name) ? argumentsOf(step) : {};
  const code = step.name === "program" && typeof given.code === "string" ? given.code : "";
  const asked = code ? {} : held(given.values ?? given), hasAsked = Object.keys(asked).length > 0;
  const notes = step.kind === "memory" ? notesOf(step) : [];
  if (!kept && !hasAsked && !code && !reads.length && !notes.length) return null;
  const name = kept ? "Figures and sources" : notes.length ? "Which notes" : code ? "The program" : hasAsked ? "What was asked" : "What it read";
  return (
    <details ref={fold} className={`fold ${styles.more}`} onToggle={(e) => { if (e.target === e.currentTarget) setOpen(e.currentTarget.open); }}>
      <summary>{name}<span className="sr"> of “{line.what || line.words}”</span><Icon name="open" /></summary>
      {open && (
        <div className={styles.inside}>
          {hasAsked && <div>{kept && <p><b>What was asked</b></p>}<Values given={asked} /></div>}
          {code && <pre className={styles.code} tabIndex={0} role="region" aria-label="The program">{code}</pre>}
          {notes.map((n) => <div key={n.head}><p><b>{n.head}</b></p><ul className="plain">{n.lines.map((l, k) => <li key={k}>{l}</li>)}</ul></div>)}
          {kept && <AnswerView answer={kept.answer} />}
          {reads.length > 0 && <div><p><b>{step.name === "helper" ? "What the helper did" : "What it read"}</b></p><Steps run={run} lines={reads} back={back} /></div>}
        </div>
      )}
    </details>
  );
}

/** Your notes that went along, those that stayed, and where they contradict each other
 *  (what harness/ask.py choose() saved). */
function notesOf(step: Step): { head: string; lines: string[] }[] {
  const list = (v: unknown) => (Array.isArray(v) ? v.map(held) : []);
  const { response } = step, short = (ref: unknown) => String(ref ?? "").slice(7, 15);
  const went = list(response.notes);
  const named = (ref: unknown) => { const n = went.find((w) => w.ref === ref); return n ? `“${String(n.note)}”` : `note ${short(ref)}`; };
  return [
    { head: response.close === false ? "Went along, though none is close to the question" : "Went along with the question", lines: went.map((n) => `${String(n.note)} (${n.kind === "reflective" ? "your lesson or correction" : "your goal, limit or preference"}, ${short(n.ref)})`) },
    { head: "These of your notes do not agree", lines: list(response.disputed).map((d) => `${(Array.isArray(d.refs) ? d.refs : []).map(named).join(" and ")}: ${String(d.why)}`) },
    { head: "Fitted too, but was left out", lines: list(response.left_out).map((n) => `${String(n.title || "A note")} (${short(n.ref)}): ${String(n.why)}`) },
  ].filter((g) => g.lines.length > 0);
}
