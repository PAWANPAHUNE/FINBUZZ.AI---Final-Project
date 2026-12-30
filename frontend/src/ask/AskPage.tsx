import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { api } from "../api/client";
import type { Run } from "../api/types";
import { answerOf, isOpen } from "../lib/answer";
import { Give, Page, Rest } from "../page/Page";
import { useAgain } from "../run/again";
import { canMark, MarkIt } from "../run/MarkIt";
import { RunLines } from "../run/RunLines";
import { RunLive } from "../run/RunLive";
import styles from "../run/run.module.css";
import { Answered } from "./Answered";
import own from "./ask.module.css";
import { Route } from "./Route";
import { useAttach } from "./useAttach";

/** As harness/runs.py MAX_QUESTION. The server decides. */
const MOST_LETTERS = 4000;
const RECENT = 8, LONG_TITLE = 90;
/** One press fills the box; nothing is asked yet. */
const EXAMPLES = ["What do 100 shares at ₹1,500 cost?", "What tax on a ₹2,00,000 gain?", "Where could I lose the most?"];
/** The answer that stands under the question. The question itself never goes into the address. */
const RESULT = "result";

/** A question in one's own words, and its answer. The ask bar does the same in one line; here are
 *  files, more time to think, and what was asked before. */
export function AskPage() {
  const [params, setParams] = useSearchParams();
  const result = params.get(RESULT) ?? "";
  const { again, key } = useAgain<{ question?: string }>();
  if (result) return <Asked key={result} id={result} />;
  return (
    <Page title="Ask" question="What do you want to know?">
      <AskForm key={key} again={again} onStarted={(run) => setParams({ [RESULT]: run })} />
      <Recent />
    </Page>
  );
}

function AskForm({ again, onStarted }: { again: { question?: string } | undefined; onStarted: (run: string) => void }) {
  const queries = useQueryClient();
  const [question, setQuestion] = useState(again?.question ?? "");
  const [deep, setDeep] = useState(false);
  const [plain, setPlain] = useState(false);
  const attach = useAttach(), box = useRef<HTMLTextAreaElement>(null);
  const services = useQuery({ queryKey: ["services"], queryFn: api.services, staleTime: Infinity });
  const ask = useMutation({
    mutationFn: async () => api.ask(question.trim(), { deep, plain: plain && !attach.any, files: await attach.collect() }),
    onSuccess: ({ id: run }) => {
      void queries.invalidateQueries({ queryKey: ["runs"] });
      onStarted(run);
    },
  });
  const send = () => { if (question.trim() && !ask.isPending) ask.mutate(); };
  return (
    <>
      <Give
        wide onRun={send} button="Ask" doing={ask.isPending ? "works" : "rests"} works="Asking" error={ask.error}
        moreName="Files, and how to think"
        more={
          <>
            <fieldset className={styles.choices}><legend className="sr">How</legend>
              <label className={styles.choice}><input type="checkbox" checked={deep} onChange={(e) => setDeep(e.target.checked)} /><span>Think hard<small>Claude, a few minutes</small></span></label>
              <label className={styles.choice}><input type="checkbox" checked={plain && !attach.any} disabled={attach.any} onChange={(e) => setPlain(e.target.checked)} /><span>Only explain or calculate<small>{attach.any ? "Not with a file: it has to be read" : "Looks nothing up, so it is faster"}</small></span></label>
            </fieldset>
            {attach.boxes}
          </>
        }
      >
        <div className={own.write}>
          <textarea
            ref={box} aria-label="Your question" rows={2} required maxLength={MOST_LETTERS} value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Write it as you would say it"
            onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); send(); } }}
          />
          <ul aria-label="Examples">{EXAMPLES.map((e) => <li key={e}><button type="button" className="button second" onClick={() => { setQuestion(e); box.current?.focus(); }}>{e}</button></li>)}</ul>
        </div>
      </Give>
      <Route typed={question.trim() !== ""} asking={ask.isPending} deep={deep} plain={plain && !attach.any} files={attach.any} services={services.data?.reduce((n, w) => n + w.capabilities.length, 0)} />
    </>
  );
}

function Asked({ id }: { id: string }) {
  const queries = useQueryClient();
  // Whoever watched it sees the answer take the place of the steps.
  const done = useCallback((run: Run) => {
    queries.setQueryData(["run", id], run);
    void queries.invalidateQueries({ queryKey: ["runs"] });
  }, [queries, id]);
  const { data: run } = useQuery({ queryKey: ["run", id], queryFn: () => api.run(id), refetchOnWindowFocus: false, refetchOnReconnect: false });
  const [watched, setWatched] = useState(false), open = !!run && isOpen(run);
  useEffect(() => { if (open) setWatched(true); }, [open]);
  if (run && !["ask", "gym"].includes(run.kind)) {
    return <Page question="This is not a question"><p><Link to={`/app/runs/${id}`} viewTransition>Open what it is</Link></p></Page>;
  }
  // A long text is no title. It stands whole under it.
  const long = (run?.title.length ?? 0) > LONG_TITLE;
  return (
    <Page key={run ? "there" : "reads"} title="Ask" question={!run ? "Your question" : long ? `${run.title.slice(0, run.title.lastIndexOf(" ", LONG_TITLE))} …` : run.title}>
      {long && <Rest name="The whole question"><p className="written">{run!.title}</p></Rest>}
      {run && !isOpen(run) && answerOf(run) ? <Answered run={run} watched={watched} /> : <RunLive runId={id} onDone={done} />}
      {canMark(run) && <Rest name="Was it right?"><MarkIt run={run} /></Rest>}
    </Page>
  );
}

function Recent() {
  const runs = useQuery({ queryKey: ["runs", "ask", "gym"], queryFn: () => api.runsOf("ask", "gym") });
  if (!runs.data?.length) return null;
  return (
    <Rest name="Asked before">
      <RunLines runs={runs.data.slice(0, RECENT)} />
      <p><Link to="/app/harness/runs?show=asked" viewTransition>All questions and jobs</Link></p>
    </Rest>
  );
}
