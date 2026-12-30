import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { answerOf, isOpen } from "../lib/answer";
import { Band } from "../lib/States";
import { useRun } from "../lib/useRun";
import { Main } from "../metal/Main";
import { Page } from "../page/Page";
import { ApprovalCard } from "../run/ApprovalCard";
import { useApprovals } from "../run/approvals";
import { useAsked } from "../workspaces/asked";
import { sentence } from "../workspaces/Panels";
import { Gate } from "./Gate";
import styles from "./places.module.css";

const LONGEST_REASON = 500;
const NOT_STOPPED = "Orders are NOT stopped by this press.";

/** One press of the menu opens this question, the second answers it. It needs no worker and no run.
 *  To allow orders again is a question of Finbuzz to a person: it stands here, and one yes answers it. */
export function StopPage() {
  const queries = useQueryClient();
  const about = useQuery({ queryKey: ["shell"], queryFn: api.shell });
  const now = useAsked({ capability: "risk.switch", given: {} });
  const [why, setWhy] = useState("");
  const said = useRef<HTMLSpanElement>(null), failed = useRef<HTMLDivElement>(null);
  const [opened] = useState(() => Date.now());
  // A press of the switch is no run, so a saved reading may be from before it. Read it now.
  const reading = now.run, old = !!reading && Date.parse(reading.created_at) < opened;
  useEffect(() => { if (old && !now.renewing) now.again(); }, [old]);
  const [stoppedAt, setStoppedAt] = useState(0);
  const press = useMutation({
    mutationFn: () => api.press("/stop", { reason: why.trim() }),
    onSuccess: () => setStoppedAt(Date.now()),
    onSettled: () => {
      void queries.invalidateQueries({ queryKey: ["shell"] });
    },
  });
  // What happened must be heard and seen, not looked for.
  useEffect(() => { (press.isError ? failed : press.isSuccess ? said : null)?.current?.focus(); }, [press.isSuccess, press.isError, press.submittedAt]);
  // Until the server was asked after it, the press itself is what is known. Later the server is right:
  // orders may have been allowed again in another window.
  const undone = press.isSuccess && about.dataUpdatedAt > stoppedAt && about.data?.stop === "open";
  const pressed = press.isSuccess && !undone;
  const state = pressed ? "stopped" : about.data?.stop;
  const answer = reading && !old && answerOf(reading);
  // Said only when it speaks of the same state.
  const reason = answer && (answer.data.allowed === true) === (state === "open") ? sentence(answer.headline.replace(/^Orders are (allowed|stopped)[:.]?\s*/, "")) : "";
  const says = pressed ? "All orders are stopped."
    : about.error ? "Whether orders are stopped is not known."
    : state === "open" ? "Orders are allowed."
    : state === "stopped" ? "Orders are stopped."
    : state ? "Orders are stopped: nobody has allowed them yet." : "";
  const closed = state === "stopped" || state === "never set", allows = closed && !pressed;
  return (
    <Page question={allows ? "May orders go out again?" : "Should all orders stop?"} title="Stop switch" close says={says && <span ref={said} tabIndex={-1} role={pressed ? "status" : undefined} className={styles.said}>{says}</span>}>
      <div ref={failed} tabIndex={-1} className={styles.said}>
        {press.isError && <Band tone="loss"><p><strong>{NOT_STOPPED}</strong> {sentence(press.error.message)} Press again, or stop the worker program.</p></Band>}
      </div>
      <Gate fills={250} open={state === "open"} label={!state ? "The state of the switch is not known" : state === "open" ? "The gate is open: a program can send practice orders" : "The gate is closed: no order goes through"}
        from={["A program", "an agent or a rule"]} at={!state ? "Not known" : state === "open" ? "Open" : "Closed by you"} to={["Practice orders", "Finbuzz sends no real ones"]} />
      {closed && <Allow key={press.submittedAt} first={allows} onOpen={() => { press.reset(); void queries.invalidateQueries({ queryKey: ["shell"] }); }} />}
      {!closed && <div className={`${styles.stop} arrive`} style={{ "--n": 7 }}>
        <div className="field">
          <label htmlFor="why">Why <span className="opt">you may leave it empty</span></label>
          <input className="input" id="why" value={why} maxLength={LONGEST_REASON} autoComplete="off" onChange={(e) => setWhy(e.target.value)} />
        </div>
        <Main doing={press.isPending ? "works" : "rests"} works="Stopping" onClick={() => press.mutate()}>Yes, stop all orders</Main>
      </div>}
      <div className={styles.notes}>
        {state === "stopped" && !pressed && reason && <p>{reason}</p>}
        {about.error && !pressed && <p>{sentence(about.error.message)} You can press all the same.</p>}
        {!allows && <p className="quiet">It works at once, also when the worker does not run. It cancels nothing that already lies at your broker.</p>}
      </div>
    </Page>
  );
}

const GAVE_NONE = "No reason given";

/** The way back. The press asks, the question says word for word what a yes does, and that yes is the only one. */
function Allow({ first, onOpen }: { first: boolean; onOpen: () => void }) {
  const [why, setWhy] = useState(""), again = useRef<HTMLDivElement>(null);
  const ask = useMutation({ mutationFn: () => api.start("risk.allow_orders", { reason: why.trim() || GAVE_NONE }) });
  const id = ask.data?.id ?? "", { run } = useRun(id), asked = useApprovals().data?.find((a) => a.run_id === id);
  const over = !!run && !isOpen(run), done = over && !!answerOf(run), queries = useQueryClient();
  // The question is there as soon as the run waits, not at the next look at the list.
  useEffect(() => { if (run?.status === "paused") void queries.invalidateQueries({ queryKey: ["approvals"] }); }, [run?.status, queries]);
  useEffect(() => { if (done) onOpen(); }, [done]);
  useEffect(() => { if (asked) again.current?.focus(); }, [asked?.id]);
  if (asked && !over) return <div ref={again} tabIndex={-1} className={`${styles.asks} arrive`}><ApprovalCard asked={asked} inRun onDecided={() => {}} /></div>;
  const busy = ask.isPending || (!!id && !over);
  return (
    <>
      <div className={`${styles.stop} arrive`} style={{ "--n": 7 }}>
        {first && (
          <div className="field">
            <label htmlFor="again">Why <span className="opt">you may leave it empty</span></label>
            <input className="input" id="again" value={why} maxLength={LONGEST_REASON} autoComplete="off" onChange={(e) => setWhy(e.target.value)} />
          </div>
        )}
        {first ? <Main doing={busy ? "works" : "rests"} works="Asking you" onClick={() => ask.mutate()}>Allow orders again</Main>
          : <button type="button" className="button second" disabled={busy} onClick={() => ask.mutate()}>Allow orders again</button>}
      </div>
      {(ask.error || (over && !done)) && <Band tone="loss"><p><strong>Orders stay stopped.</strong> {sentence(ask.error?.message ?? run!.reason)}</p></Band>}
    </>
  );
}
