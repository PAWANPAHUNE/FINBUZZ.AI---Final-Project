import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router";
import { api } from "../api/client";
import { answerOf, isOpen } from "../lib/answer";
import { Failed } from "../lib/States";
import { useRun } from "../lib/useRun";
import { useUrlState } from "../lib/useUrlState";
import { Core } from "../metal/Core";
import { Main } from "../metal/Main";
import { Page } from "../page/Page";
import { ApprovalCard } from "../run/ApprovalCard";
import { useAsked } from "../run/approvals";
import { usePortfolios } from "../workspaces/portfolios";
import styles from "./first.module.css";
import { Hang } from "./Hang";
import { EXAMPLE, exampleHoldings, STEPS, useVisit } from "./visit";

const OWN = "/app/c/portfolio.save";

/** What a person who has just signed in is asked, once: look round with holdings that nobody owns,
 *  or begin with their own. Today shows it as long as nothing is saved and nothing was chosen; it
 *  is found again under Settings. */
export function FirstPage() {
  const visit = useVisit(), go = useNavigate(), queries = useQueryClient();
  const { names, reading, lost } = usePortfolios(true);
  const [run, setRun] = useUrlState("result");
  const press = useMutation({
    mutationFn: ({ capability, given }: { capability: string; given: Record<string, unknown> }) => api.start(capability, given),
    // To its own address: Today turns into the day as soon as something is saved.
    onSuccess: ({ id }) => void go(`/app/first?result=${id}`),
  });
  const begin = () => { visit.go(1); void go("/app", { viewTransition: true }); };
  const [saved, setSaved] = useState(false), there = names.includes(EXAMPLE);
  const over = (saves: boolean) => {
    void queries.invalidateQueries({ queryKey: ["runs"] });
    if (saves) setSaved(true); else setRun("");
  };
  // The day opens once the list of what is saved has it, so that nobody sees an empty one first.
  useEffect(() => { if (saved && there) begin(); }, [saved, there]);
  if (run) return <Asks id={run} onOver={over} onBack={() => setRun("")} onGo={begin} />;
  if (lost) return <Page question={ASK} title="First visit"><Failed error={new Error(lost)} /></Page>;
  if (reading) return <Page question={ASK} title="First visit"><div className={styles.rests}><Core size={132} state="reaches" toward={0.25} label="Reading what is saved" /></div></Page>;
  if (names.length) return <Round onBegin={begin} away={names.includes(EXAMPLE) ? () => press.mutate({ capability: "portfolio.delete", given: { name: EXAMPLE } }) : undefined} error={press.error} />;
  return <Choose works={press.isPending} error={press.error} onExample={() => press.mutate({ capability: "portfolio.save", given: exampleHoldings() })} onOwn={() => visit.go(1)} onNot={() => { visit.go("over"); void go("/app", { viewTransition: true }); }} />;
}

const ASK = "Where shall we begin?";

function Choose({ works, error, onExample, onOwn, onNot }: { works: boolean; error: Error | null; onExample: () => void; onOwn: () => void; onNot: () => void }) {
  const [near, setNear] = useState(0);
  const parts = useMemo(() => exampleHoldings().holdings.map((h) => h.quantity * h.average_cost), []);
  const on = (n: number) => ({ onPointerEnter: () => setNear(n), onPointerLeave: () => setNear(0), onFocus: () => setNear(n), onBlur: () => setNear(0) });
  return (
    <Page question={ASK} title="First visit" says="With a made-up example, or with your own?">
      <div className={styles.both}>
      <Hang parts={parts} near={near} />
      <div className={styles.ways}>
        <section className="arrive" style={{ "--n": 6 }} {...on(1)}>
          <h2>Eight <span>made-up</span> holdings</h2><p>Real prices, and nothing of yours</p>
          <Main doing={works ? "works" : "rests"} works="Getting them" onClick={onExample}>Look round</Main>
        </section>
        <section className="arrive" style={{ "--n": 8 }} {...on(2)}>
          <h2>What I own</h2><p>Typed in, or from a statement</p>
          <Link className="button second" to={OWN} onClick={onOwn} viewTransition>Begin with my own</Link>
        </section>
      </div>
      {error && <Failed error={error} />}
      <button type="button" className={`button bare arrive ${styles.not}`} style={{ "--n": 10 }} onClick={onNot}>Not now, show me the market</button>
      </div>
    </Page>
  );
}

/** Something is saved already: then the four steps go over that. */
function Round({ onBegin, away, error }: { onBegin: () => void; away?: (() => void) | undefined; error: Error | null }) {
  return (
    <Page question="Shall I show you round?" title="First visit" says="Four steps on the real pages. You can leave at any time.">
      <ol className={styles.trail}>
        {STEPS.map((s, n) => <li key={s.to} className="arrive" style={{ "--n": n + 5 }}><i aria-hidden="true">{n + 1}</i><b>{s.name}</b></li>)}
      </ol>
      <div className={`${styles.begin} arrive`} style={{ "--n": 10 }}>
        <Main onClick={onBegin}>Show me round</Main>
        {away && <button type="button" className="button bare" onClick={away}>Take the made-up example away</button>}
      </div>
      {error && <Failed error={error} />}
    </Page>
  );
}

/** Finbuzz asks before it writes, here for the first time: the question itself, and what came of it. */
function Asks({ id, onOver, onBack, onGo }: { id: string; onOver: (saves: boolean) => void; onBack: () => void; onGo: () => void }) {
  const { run, error } = useRun(id), { asked, error: unread } = useAsked(run);
  const over = !!run && !isOpen(run), done = over && !!answerOf(run), saves = run?.ref === "portfolio.save";
  useEffect(() => { if (done) onOver(saves); }, [done]);
  // It was done, and only what it holds is kept back: a source lets nobody but the owner see it.
  const hidden = over && !done && !!run.result?.reason_code?.startsWith("right_missing");
  const why = run?.reason ? ` ${run.reason[0]!.toUpperCase()}${run.reason.slice(1)}.` : "";
  const says = hidden ? "It is done. Only the owner of this Finbuzz may see these prices." : over && !done ? `Nothing was changed.${why}` : "It changes nothing without your yes, and this is how it asks.";
  const wrong = error ?? unread;
  let shown: ReactNode = <div className={styles.rests}><Core size={132} state="thinks" label={done ? "Reading your day" : run?.progress || "Finbuzz writes down what it wants to do"} /></div>;
  if (wrong) shown = <Failed error={wrong} />;
  else if (over && !done) shown = <div className={styles.rests}><Core size={132} state={hidden ? "rests" : "refused"} label /><Main onClick={hidden ? onGo : onBack}>{hidden ? "Go on" : "Choose again"}</Main></div>;
  else if (asked.length && run) shown = asked.map((a) => <ApprovalCard key={a.id} asked={a} inRun onDecided={() => undefined} />);
  return (
    <Page question="May Finbuzz do this for you?" title="First visit" close says={says}>
      <div className={styles.asks}>{shown}</div>
    </Page>
  );
}
