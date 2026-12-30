import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router";
import { api, ApiError } from "../api/client";
import type { Run } from "../api/types";
import { AnswerView } from "../capability/AnswerView";
import { Written } from "../capability/Written";
import { answerOf, isOpen } from "../lib/answer";
import { moment } from "../lib/figures";
import { Icon } from "../lib/Icon";
import { Band, Failed, Loading } from "../lib/States";
import { useRun } from "../lib/useRun";
import { Block } from "../shell/Sheet";
import { ApprovalCard } from "./ApprovalCard";
import { useAsked } from "./approvals";
import { useNames } from "./names";
import { proofOf } from "./proof";
import { Reply } from "./Reply";
import { placeOf, Steps, type Back } from "./Steps";
import { flowOf, held, storyOf, writing, type Line } from "./story";
import { useSaid } from "./useSaid";
import styles from "./run.module.css";

/** How long a pressed "Go on now" may take before it can be pressed again. */
const RESUMED_MS = 6000;
const NOT_KEPT = "not_kept";
const MADE_UP = ["synthetic", "fixture"];
/** Exams and improvements have results of another kind: `RunPage` shows them. */
const OWN_RESULT = ["exam", "improve"];

/** A run as it goes on: every step when it starts and what came of it, what is being written, what
 *  waits for a yes, and the answer. It brings its own sections, also inside a `Block`.
 *  `onDone` is called once, with the whole run, when it is over (also when it was over already). */
export function RunLive({ runId, onDone }: { runId: string; onDone?: (run: Run) => void }) {
  const { run, text, line, error } = useRun(runId);
  const told = useRef("");
  useEffect(() => {
    if (run && line === "over" && told.current !== run.id) {
      told.current = run.id;
      onDone?.(run);
    }
  }, [run, line, onDone]);
  if (!run) return <div className={styles.live}><Block>{error ? <Failed error={error} /> : <Loading what="Reading the run" />}</Block></div>;
  return <Going key={run.id} run={run} text={text} lost={line === "again"} />;
}

function Going({ run, text, lost }: { run: Run; text: string; lost: boolean }) {
  const open = isOpen(run);
  // Who saw it work reads on downwards. Who opens it later sees the answer first.
  const [watched] = useState(open);
  const small = run.kind === "service";
  const names = useNames(!small);
  const lines = useMemo(() => storyOf(run, names), [run, names]);
  const proof = useMemo(() => proofOf(lines, run.title, String(held(run.result?.payload).text ?? "")), [lines, run.title, run.result]);
  const { asked: all, known, error } = useAsked(run);
  const { back, go } = useJump();
  const place = useRef<HTMLElement>(null);
  const [decided, setDecided] = useState<{ id: string; yes: boolean; at: number } | null>(null);
  // The list may still hold for a moment what was just answered.
  const asked = all.filter((a) => a.id !== decided?.id);
  const answered = !asked.length && decided?.at === run.steps.length ? decided : null;
  const answer = answerOf(run);
  const said = useSaid(sentence(run, lines, asked.map((a) => a.says), answered, lost, !!answer), asked.length > 0 || !!answered || !open, !open);
  const waits = run.status === "paused";
  const draft = open && !waits && !small ? writing(text, run.steps) : "";
  // After a pause the time counts from there, not from the last step before it.
  const since = useSince(run.steps.at(-1)?.at ?? run.created_at, waits);

  const work = (
    <Block margin={small ? undefined : <AboutSteps open={open} />}>
      {(open || watched) && <Head run={run} lost={lost} canGoOn={waits && !answered && (run.reason_code !== "approval" || (known && !asked.length))} waitsForYes={asked.length > 0} hasAnswer={!!answer} answerAt={answerPlace(run.id)} />}
      {waits && !answered && !asked.length && run.reason && (run.reason_code !== "approval"
        ? <Band tone="doubt" icon="clock"><p><strong>{sentenceOf(run.reason)}</strong> {run.resume_at && `Finbuzz tries again on ${moment(run.resume_at)}. `}What is done so far is saved.</p></Band>
        : known && <Band tone="doubt" icon="clock"><p><strong>The question is no longer open.</strong> It was answered in another place, or nobody answered in time. Then it was not done. {run.kind === "gym" ? "“Go on now” works on without it." : "After “Go on now” the work ends at this step."}</p></Band>)}
      {error && <Failed error={error} />}
      <h2 className={small ? "sr" : undefined} ref={place as React.RefObject<HTMLHeadingElement>} tabIndex={-1}>{open || watched || small ? "Steps" : "How it was worked out"}</h2>
      {lines.length === 0 && !open && <p>No step was saved.</p>}
      {lines.some((l) => l.state === "bare") && <p className="small quiet">Steps with a lock were done, but what they hold is not shown: the terms of a source do not allow keeping it, or this account may not see it.</p>}
      <Steps
        name="Steps" run={run.id} lines={lines} back={back} planned={planned(run, lines)}
        now={!open ? undefined : asked.length ? { what: "Waits for your yes", since: run.created_at, still: true }
          : waits ? { what: answered ? "Going on" : "Waits", since: run.created_at, still: true }
            : { what: doing(run), since, children: draft && <Draft text={draft} /> }}
      />
      {asked.length > 0 && (
        <div className={styles.waiting}>
          {asked.map((a) => <ApprovalCard key={a.id} asked={a} inRun onDecided={(yes) => { setDecided({ id: a.id, yes, at: run.steps.length }); place.current?.focus({ preventScroll: true }); }} />)}
        </div>
      )}
      {answered && open && <p>{decidedText(run, answered.yes)}</p>}
    </Block>
  );
  const result = !open && (
    <div id={answerPlace(run.id)} tabIndex={-1} className={styles.result}>
      {answer
        ? ["ask", "gym"].includes(run.kind)
          ? <Reply run={run} proof={proof} at={(ref) => placeOf(run.id, ref)} onGo={go} />
          : <AnswerView answer={answer} madeUp={MADE_UP.includes(run.result!.provenance_kind)} />
        : !(OWN_RESULT.includes(run.kind) && run.status === "done") && <Block><NoAnswer run={run} /></Block>}
    </div>
  );
  return (
    <div className={styles.live}>
      <p className="sr" role="status">{said}</p>
      {watched ? <>{work}{result}</> : <>{result}{work}</>}
    </div>
  );
}

const answerPlace = (run: string) => `answer-${run.slice(0, 8)}`;
const sentenceOf = (reason: string) => `${reason[0]?.toUpperCase() ?? ""}${reason.slice(1)}${/[.!?]$/.test(reason) ? "" : "."}`;

/** "Lead agent is thinking, step 3" is a sentence already; before the first step the
 *  server only says that it began. */
const doing = (run: Run) => (run.status === "queued" ? "Waiting for its turn" : /^Working on: |^$/.test(run.progress) ? "Getting ready" : run.progress);

const planned = (run: Run, lines: Line[]) =>
  run.kind === "workflow" && isOpen(run) ? flowOf(run).filter((p) => !lines.some((l) => l.key === `flow:${p.id}`)) : [];

/** Only the Gym works on after a no. A service and a workflow end there. */
const decidedText = (run: Run, yes: boolean) =>
  yes ? "You said yes. Finbuzz does exactly this and goes on." : `You said no. It will not be done, and ${run.kind === "gym" ? "Finbuzz goes on" : "the work ends here"}.`;

/** The newest thing, for a screen reader. */
function sentence(run: Run, lines: Line[], asks: string[], answered: { yes: boolean } | null, lost: boolean, hasAnswer: boolean): string {
  if (!isOpen(run)) return hasAnswer ? `${run.state}. The answer is here.` : `${run.state}. ${run.reason}`;
  if (asks.length) return `Finbuzz waits for your yes or no. ${asks[0]}`;
  if (answered) return decidedText(run, answered.yes);
  if (run.status === "paused") return `${run.state}. ${run.reason}`;
  if (lost) return "The connection was lost. Reconnecting.";
  const last = lines.findLast((l) => l.step);
  return last ? `Step ${lines.indexOf(last) + 1}: ${last.what || last.words}. ${last.came}` : "";
}

/** What it does, and the way to stop it. It stays in sight. */
function Head({ run, lost, canGoOn, waitsForYes, hasAnswer, answerAt }: { run: Run; lost: boolean; canGoOn: boolean; waitsForYes: boolean; hasAnswer: boolean; answerAt: string }) {
  const queries = useQueryClient();
  const steer = useMutation({
    mutationFn: (wanted: "resume" | "cancel") => api.steer(run.id, wanted),
    // It ended, or another window did it first: what is shown is old.
    onError: (error) => { if (error instanceof ApiError && error.status === 409) void queries.invalidateQueries({ queryKey: ["run", run.id] }); },
  });
  const { reset } = steer, resumed = steer.variables === "resume" && steer.isSuccess, waits = run.status === "paused";
  // It goes on. It may wait a second time, also unseen, and then the button must be there again.
  // That it went on can be heard before the answer to the press comes.
  const wentOn = useRef(false);
  useEffect(() => { if (!waits) wentOn.current = true; }, [waits]);
  useEffect(() => {
    if (!resumed) return;
    if (!waits || wentOn.current) return reset();
    const later = setTimeout(reset, RESUMED_MS);
    return () => clearTimeout(later);
  }, [resumed, waits, reset]);
  const open = isOpen(run);
  const stopping = open && (run.wanted === "cancel" || (steer.variables === "cancel" && (steer.isPending || steer.isSuccess)));
  const resuming = run.status === "paused" && steer.variables === "resume" && (steer.isPending || steer.isSuccess);
  return (
    <>
      <div className={styles.bar}>
        <p>
          <strong>{stopping ? "Stopping" : resuming ? "Going on" : waitsForYes ? "Waiting for your yes" : run.state}</strong>
          {open && lost && <span className="why"> The connection was lost. Reconnecting. What you see was saved before.</span>}
        </p>
        <div className="row">
          {canGoOn && !stopping && <button type="button" className="button" disabled={resuming} onClick={() => { wentOn.current = false; steer.mutate("resume"); }}>Go on now</button>}
          {open && <button type="button" className="button second" disabled={stopping} onClick={() => steer.mutate("cancel")}><Icon name="stop" />{stopping ? "Stopping" : "Stop"}</button>}
          {!open && hasAnswer && run.kind !== "service" && <a className="button second" href={`#${answerAt}`} onClick={(e) => { e.preventDefault(); show(document.getElementById(answerAt)); }}><Icon name="down" />Go to the answer</a>}
        </div>
      </div>
      {steer.error && open && <Band tone="loss"><p><strong>That did not work.</strong> {steer.error.message}.</p></Band>}
    </>
  );
}

function AboutSteps({ open }: { open: boolean }) {
  return (
    <>
      {open ? <p>Each step appears when it is saved. You can leave this page: the work goes on.</p> : <p>Every step is kept with the run, also a wrong one.</p>}
      <p>Words in this type of letter are the model’s: <span className={styles.sample}>like these</span>. Everything else is worked out by code.</p>
      <p>The time beside a step is how long it took.</p>
    </>
  );
}

/** Words that a model writes right now. After a reload the saved step stands here instead. */
function Draft({ text }: { text: string }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // The newest words stay in sight inside the box, unless the person reads further up.
    const at = box.current;
    if (at && at.scrollHeight - at.scrollTop - at.clientHeight < 120) at.scrollTop = at.scrollHeight;
  }, [text]);
  return (
    <div className={styles.draft}>
      <p className="small quiet">Being written, not checked yet</p>
      <div ref={box} tabIndex={0} role="region" aria-label="Being written"><Written text={text} /></div>
    </div>
  );
}

function NoAnswer({ run }: { run: Run }) {
  if (run.reason_code === NOT_KEPT) return <><h2>No longer kept</h2><p>{sentenceOf(run.reason)}</p><Again run={run} /></>;
  if (run.status === "cancelled") {
    return (
      <>
        <h2>You stopped this</h2>
        <p>The steps that were done are kept. A stopped run cannot go on from there; giving the task again begins it anew.</p>
        <Again run={run} />
      </>
    );
  }
  const failed = run.status === "failed" || run.result?.status === "error" || run.result?.status === "provider_error";
  const why = run.reason || (run.result?.status === "blocked_policy" ? "It is an opinion on an investment, and those are open to the founder only" : run.state);
  return (
    <>
      <h2>There is no answer</h2>
      <Band tone={failed ? "loss" : "doubt"}><p>{sentenceOf(why)} Nothing was made up in its place.</p></Band>
      <Again run={run} />
    </>
  );
}

/** Opens the form with the same words. They go along beside the address, never in it. */
function Again({ run }: { run: Run }) {
  if (run.kind === "ask") return <p><Link className="button second" to="/app/ask" state={{ again: { question: run.title } }} viewTransition>Ask this again</Link></p>;
  if (run.kind === "gym") return <p><Link className="button second" to="/app/agents" state={{ again: held(run.input.given) }} viewTransition>Give this task again</Link></p>;
  return null;
}

function show(place: HTMLElement | null): void {
  if (!place) return;
  place.scrollIntoView({ block: "start" });
  place.focus({ preventScroll: true });
}

/** From a figure of the answer to its step, and back to the same figure. The step does the rest. */
function useJump(): { back: Back | undefined; go: (ref: string, from: HTMLElement) => void } {
  const [back, setBack] = useState<Back>();
  const go = (ref: string, from: HTMLElement) => setBack({
    ref, isThere: { current: false },
    go: () => { setBack(undefined); from.focus({ preventScroll: true }); from.scrollIntoView({ block: "center" }); },
  });
  return { back, go };
}

/** The later of the last step and the moment it went on after a wait. */
function useSince(step: string, waits: boolean): string {
  const [woke, setWoke] = useState("");
  const before = useRef(waits);
  useEffect(() => {
    if (before.current && !waits) setWoke(new Date().toISOString());
    before.current = waits;
  }, [waits]);
  return woke && new Date(woke) > new Date(step) ? woke : step;
}
