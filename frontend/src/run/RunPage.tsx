import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link, useParams } from "react-router";
import { api } from "../api/client";
import type { Run as Kept, Step } from "../api/types";
import { AnswerView } from "../capability/AnswerView";
import { Legend } from "../capability/Legend";
import { nextSteps } from "../capability/next";
import { answerOf, isOpen } from "../lib/answer";
import { figure, moment, number } from "../lib/figures";
import { Icon } from "../lib/Icon";
import { modelName } from "../lib/models";
import { Block, useTitle } from "../shell/Sheet";
import { canMark, MarkIt } from "./MarkIt";
import { useNames } from "./names";
import { proofOf } from "./proof";
import { Reply } from "./Reply";
import { Run } from "./Run";
import { KIND } from "./RunLines";
import { RunLive } from "./RunLive";
import { held, storyOf, took } from "./story";
import { Values } from "./Values";
import styles from "./run.module.css";

/** Any run: what it was asked, what it answered, and every step of the way. */
export function RunPage() {
  const { id = "" } = useParams();
  return <OneRun key={id} id={id} />;
}

/** The picture of the run, then what came out, then the record for somebody who checks. */
function OneRun({ id }: { id: string }) {
  // Run reads and listens. This looks at the same place.
  const { data: run } = useQuery({ queryKey: ["run", id], queryFn: () => api.run(id), refetchOnWindowFocus: false, refetchOnReconnect: false });
  const over = run && !isOpen(run) ? run : undefined;
  return (
    <>
      <RunHead run={run} />
      <Told id={id} run={over} />
      {over && <OwnResult run={over} />}
      {canMark(over) && <MarkIt run={over} />}
      {over && <GoOn run={over} />}
      {run && <Entered run={run} />}
      {over && over.steps.length > 0 && <Record run={over} />}
      <Legend />
    </>
  );
}

/** How it was done, and its answer. A run of an older Finbuzz has only its steps. */
function Told({ id, run }: { id: string; run: Kept | undefined }) {
  const [look, setLook] = useState<{ ref: string; n: number } | null>(null), hasStory = useQuery({ queryKey: ["story", id], queryFn: () => api.story(id), retry: false, refetchOnWindowFocus: false });
  const names = useNames(!!run && run.kind !== "service"), answer = run && answerOf(run);
  const proof = useMemo(() => run && proofOf(storyOf(run, names), run.title, String(held(run.result?.payload).text ?? "")), [run, names]);
  if (hasStory.error) return <RunLive runId={id} />;
  return (
    <>
      <Run id={id} look={look} />
      {answer && proof && (["ask", "gym"].includes(run.kind) || run.ref === "gym.task"
        ? <Reply run={run} proof={proof} at={(ref) => `step-${ref}`} onGo={(ref) => setLook((was) => ({ ref, n: (was?.n ?? 0) + 1 }))} />
        : <AnswerView answer={answer} madeUp={MADE_UP.includes(run.result!.provenance_kind)} />)}
    </>
  );
}
const MADE_UP = ["synthetic", "fixture"];

/** The question word for word, what kind of run it is and when. */
function RunHead({ run }: { run: Kept | undefined }) {
  useTitle(run ? run.title.slice(0, 60) : "Run");
  return (
    <Block>
      <nav aria-label="Where you are" className="small"><Link to="/app/harness/runs" viewTransition>All runs</Link> <span className="quiet">/ {run ? `${KIND[run.kind]}, ${moment(run.created_at)}` : "Run"}</span></nav>
      <h1 className={styles.title}>{run ? run.title : "Run"}</h1>
    </Block>
  );
}

function GoOn({ run }: { run: Kept }) {
  const next = nextSteps(run), again = run.kind === "service";
  if (!next.length && !again && run.kind !== "gym") return null;
  return (
    <Block>
      <h2 className="as-h3">Go on with this</h2>
      <div className="row">
        {next.map((n) => <Link key={n.to} className="button second" to={n.to} viewTransition>{n.text}</Link>)}
        {again && <Link className="button second" to={`/app/c/${run.ref}?result=${run.id}`} viewTransition>Change the values and work it out again</Link>}
        {run.kind === "gym" && <Link className="button second" to={`/app/agents/${run.id}`} viewTransition>Open it in the Gym</Link>}
      </div>
    </Block>
  );
}

/** What went in, as it was read: nothing is rounded or put into other words. */
function Entered({ run }: { run: Kept }) {
  const given = held(run.input.given);
  if (!["service", "workflow", "gym"].includes(run.kind) || Object.keys(given).length === 0) return null;
  return (
    <Block margin={<p>As it was read, before anything was worked out.</p>}>
      <h2>What you entered</h2>
      <details className="fold"><summary>Every value<Icon name="open" /></summary><Values given={given} /></details>
    </Block>
  );
}

const TOLD: Record<string, string> = { base: "current", inv: "proposal A", dom: "proposal B", compose: "combined" };
const records = (v: unknown) => (Array.isArray(v) ? v.map(held) : []);

/** Exams of models and improvements have results of their own shape. */
function OwnResult({ run }: { run: Kept }) {
  const result = held(run.result);
  if (run.kind === "exam") {
    return <>{records(result.results).map((x, n) => (
      <Block key={n}>
        <h2>{String(x.task_class)}: {modelName(String(x.model))}</h2>
        <p><span className={`chip ${x.passed ? "gain" : "loss"}`}><Icon name={x.passed ? "check" : "cross"} />{x.passed ? "Passed" : "Not passed"}</span></p>
        <Values given={held(x.scores)} />
      </Block>
    ))}</>;
  }
  if (run.kind !== "improve") return null;
  return <>{records(result.tasks).map((t, n) => (
    <Block key={n} margin={<p><Link to="/app/harness/improvement" viewTransition>See the exact changes and lessons</Link></p>}>
      <h2>{String(t.means)}</h2>
      <p>{String(t.why)}.</p>
      <dl className="facts">
        {Object.entries(held(t.learning)).map(([k, v]) => <div key={k}><dt>Learning notices, {TOLD[k] ?? k}</dt><dd>{(Number(v) * 100).toFixed(1)}%</dd></div>)}
        <div><dt>Tries</dt><dd>{figure(held(t.ledger).tries as number)}</dd></div>
        <div><dt>Proposals</dt><dd>{figure(held(t.ledger).proposals as number)}</dd></div>
        <div><dt>Earlier lessons used</dt><dd>{figure(Array.isArray(t.lessons_used) ? t.lessons_used.length : null)}</dd></div>
      </dl>
    </Block>
  ))}</>;
}

/** The record as it is kept, for somebody who checks: keys, tokens, prompts, charges. */
function Record({ run }: { run: Kept }) {
  const calls = run.steps.filter((s) => s.kind === "model");
  const paid = calls.filter((s) => Number(s.charged_usd) > 0).length;
  // The old page works out again whatever is code. No route under /api does.
  const canRepeat = run.kind === "ask" && run.status === "done";
  return (
    <Block margin={<><p>Tokens are the pieces a model reads and writes. “Reused” ones were read in an earlier call.</p><p>A prompt’s mark changes with its smallest change.</p></>}>
      <h2>The record</h2>
      {run.finished_at && <p>It began on {moment(run.created_at)} and took {took(new Date(run.finished_at).valueOf() - new Date(run.created_at).valueOf())}.</p>}
      {calls.length > 0 && <p>{number(calls.length, calls.length === 1 ? "model call" : "model calls")}. {paid === 0 ? "Nothing was charged." : `${paid === 1 ? "One was" : `${paid} were`} charged: the table says how much.`}</p>}
      <details className="fold">
        <summary>Every step as a table, {run.steps.length}<Icon name="open" /></summary>
        <div className="t-wrap" tabIndex={0} role="region" aria-label="Every step">
          <table className="t">
            <thead><tr><th scope="col">Step</th><th scope="col">Name</th><th scope="col" className="n">Time</th><th scope="col" className="n">Tokens in</th><th scope="col" className="n">Reused</th><th scope="col" className="n">Out</th><th scope="col" className="n">Charged</th><th scope="col">Prompt</th></tr></thead>
            <tbody>{run.steps.map((s) => <Row key={s.id} step={s} />)}</tbody>
          </table>
        </div>
      </details>
      {canRepeat && <p><a href={`/runs/${run.id}?replay=1`}>Repeat this from the record</a>. <span className="small quiet">The old page works out every part again that is code. No model is asked.</span></p>}
    </Block>
  );
}

function Row({ step }: { step: Step }) {
  const isModel = step.kind === "model";
  const tokens = (n: number) => <td className="n">{isModel && number(n)}</td>;
  return (
    <tr>
      <th scope="row">{step.key}</th><td>{step.name}{step.kind === "failure" && " did not answer"}</td><td className="n">{took(step.ms)}</td>
      {tokens(step.input_tokens)}{tokens(step.cached_tokens)}{tokens(step.output_tokens)}
      <td className="n">{isModel && (Number(step.charged_usd) > 0 ? `$${step.charged_usd}` : "nothing")}</td>
      <td>{[step.prompt_name, step.prompt_digest?.slice(0, 8)].filter(Boolean).join(" ")}</td>
    </tr>
  );
}
