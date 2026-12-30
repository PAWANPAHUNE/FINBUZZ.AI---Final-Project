import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router";
import { api, type ApiError } from "../api/client";
import type { Run } from "../api/types";
import { answerOf, isOpen } from "../lib/answer";
import { Icon } from "../lib/Icon";
import { Band, Failed } from "../lib/States";
import { useRun } from "../lib/useRun";
import { ApprovalCard } from "../run/ApprovalCard";
import { useAsked as useQuestions } from "../run/approvals";
import { useLong } from "../workspaces/asked";
import { sentence } from "../workspaces/Panels";
import { bare } from "./practiceData";
import styles from "./practice.module.css";

const LONG_MS = 5000;

export interface Press {
  capability: string;
  /** What was typed, for the server to read. */
  sent?: Record<string, string>;
  /** Exact values. */
  given?: Record<string, unknown>;
}

export interface Pressed {
  /** The run that came of the last press. "" before the first one. */
  id: string;
  busy: boolean;
  error: ApiError | null;
  press: (one: Press) => void;
  over: () => void;
  forget: () => void;
}

/** One press of a person and the run that comes of it. A second press while it works does nothing. */
export function usePress(): Pressed {
  const queries = useQueryClient();
  const [id, setId] = useState("");
  const [works, setWorks] = useState(false);
  const start = useMutation<{ id: string }, ApiError, Press>({
    mutationFn: ({ capability, sent, given }) => (sent ? api.submit(capability, sent) : api.start(capability, given ?? {})),
    onSuccess: (made) => { setId(made.id); setWorks(true); },
  });
  const busy = start.isPending || works;
  const over = useCallback(() => {
    setWorks(false);
    // The panels look there whether a record was changed since they were worked out.
    void queries.invalidateQueries({ queryKey: ["runs"] });
  }, [queries]);
  return { id, busy, error: start.error, press: (one) => { if (!busy) { setId(""); start.mutate(one); } }, over, forget: () => { setId(""); setWorks(false); start.reset(); } };
}

/** A run that a press started: what it does, what it asks, and what came of it. */
export function Follow({ pressed, says, onOver, children }: {
  pressed: Pick<Pressed, "id" | "over">; says: string; onOver?: (run: Run) => void; children?: (run: Run) => ReactNode;
}) {
  const { run, line, error } = useRun(pressed.id);
  const { asked, known } = useQuestions(run);
  const [answered, setAnswered] = useState("");
  const place = useRef<HTMLDivElement>(null);
  const told = useRef(false);
  useEffect(() => {
    if (!run || line !== "over" || told.current) return;
    told.current = true;
    pressed.over();
    onOver?.(run);
  }, [run, line]);
  const waits = asked.filter((a) => a.id !== answered);
  // A question must be seen at once, also when it stands below the edge.
  useEffect(() => { if (waits.length) place.current?.scrollIntoView({ block: "nearest" }); }, [waits.length]);
  if (!run) return error ? <Failed error={error} /> : <Works says={says} />;
  if (isOpen(run)) {
    const lost = run.status === "paused" && run.reason_code === "approval" && known && !waits.length && !answered;
    return (
      <div ref={place} className={styles.follow}>
        {waits.map((a) => <ApprovalCard key={a.id} asked={a} inRun onDecided={() => setAnswered(a.id)} />)}
        {lost
          ? <Band tone="doubt" icon="clock"><p><strong>The question is no longer open.</strong> It was answered in another window or got too old. <Link to={`/app/runs/${run.id}`} viewTransition>See the run</Link></p></Band>
          : !waits.length && (run.status === "paused" && run.reason_code !== "approval" ? <p className="why" role="status">{sentence(run.reason)}</p> : <Works says={says} progress={run.progress} />)}
      </div>
    );
  }
  return <>{children ? children(run) : <Outcome run={run} />}</>;
}

/** What it does now. When it takes long, why: the first look at a year asks a source for its prices. */
function Works({ says, progress = "" }: { says: string; progress?: string }) {
  const long = useLong(true, LONG_MS);
  const { data } = useQuery({ queryKey: ["models"], queryFn: api.models, enabled: long });
  if (long && data && !data.worker_alive) return <p className="why" role="alert">The background worker does not run, so nothing is worked out. Start Finbuzz again.</p>;
  return <p className="quiet" role="status">{says}{long && `. ${progress && !/^Working on: /.test(progress) ? `${progress}. ` : ""}This takes longer: a source is being asked for prices that are not here yet`}</p>;
}

/** The answer in its first sentence, or why there is none. */
export function Outcome({ run, children }: { run: Run; children?: ReactNode }) {
  const answer = answerOf(run);
  if (!answer) return <Band tone={run.status === "failed" ? "loss" : "doubt"}><p>{sentence(run.reason || run.state)}</p></Band>;
  return (
    <div className={styles.outcome}>
      <p role="status"><Icon name={answer.status === "ok" ? "check" : "alert"} className={styles.sign} /> {bare(answer.headline)} <Link className="small" to={`/app/c/${run.ref}?result=${run.id}`} viewTransition>Open in full<span className="sr">: {run.title}</span></Link></p>
      {children}
    </div>
  );
}

/** Why a press was not even started, in the server's words. */
export const NotStarted = ({ error }: { error: ApiError | null }) => error && (
  <div className="band loss" role="alert">
    <Icon name="alert" />
    <div><p><strong>Nothing was started.</strong></p>{error.problems.map((p, n) => <p key={n}>{sentence([p.where, p.problem].filter(Boolean).join(" "))}</p>)}</div>
  </div>
);
