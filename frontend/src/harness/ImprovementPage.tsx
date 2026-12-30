import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { api } from "../api/client";
import { number } from "../lib/figures";
import { Icon } from "../lib/Icon";
import { Band, Failed } from "../lib/States";
import { Main } from "../metal/Main";
import { Behind } from "../page/Feature";
import { Page } from "../page/Page";
import { IDEAS, TRIALS, WAITING, WITH_AND_WITHOUT } from "../workspaces/improve";
import { Changes, Lessons } from "../workspaces/ImproveParts";
import { Panels } from "../workspaces/Panels";
import type { Held, Place } from "../workspaces/types";
import styles from "./places.module.css";

const HERE = { key: "", url: new URLSearchParams(), portfolio: "" } as unknown as Place;
const panels = (all: Held[]) => () => <Panels panels={all} place={HERE} plain />;

/** One stream: a proposal, three trials, and the two places where it can end. The counts are real. */
export function ImprovementPage() {
  const queries = useQueryClient(), { data, error, refetch } = useQuery({ queryKey: ["improve"], queryFn: api.improve });
  const [asks, setAsks] = useState(false);
  const start = useMutation({ mutationFn: () => api.press("/improve"), onSuccess: () => { setAsks(false); return queries.invalidateQueries({ queryKey: ["runs"] }); } });
  const count = (status: string) => data?.changes.filter((c) => c.status === status).length ?? 0;
  const kept = count("adopted"), refused = count("rejected"), undone = count("undone"), tried = !!data?.changes.length;
  return (
    <Page question="Do my agents get better?" title="Improvement" close lead={!asks && !start.isSuccess && <Main onClick={() => setAsks(true)}>Try to improve them</Main>}
      says={data && (kept ? `Yes: ${kept} ${kept === 1 ? "change is" : "changes are"} in use. Each won three times.` : data.changes.length ? "Not yet: nothing has won three times." : "Not tried yet, so nothing has changed. A change must win three times to be used.")}>
      {start.isSuccess && <Band icon="check"><p role="status">It has started. <Link to="/app/harness/runs" viewTransition>Watch it under All runs</Link></p></Band>}
      {start.isError && <Band tone="loss"><p><strong>It did not start.</strong> {start.error.message}</p></Band>}
      {asks && (
        <div className="slab over arrive" style={{ display: "grid", gap: "var(--s-4)", padding: "var(--s-5)" }} role="group" aria-label="What it uses">
          <p>It uses about 30 free Groq requests and 8 calls of your Claude plan, in 10 to 20 minutes.</p>
          <div className="row"><Main autoFocus doing={start.isPending ? "works" : "rests"} works="Starting it" onClick={() => start.mutate()}>Yes, start it</Main><button type="button" className="button bare" onClick={() => setAsks(false)}>Not now</button></div>
        </div>
      )}
      {error && <Failed error={error} again={() => void refetch()} />}
      <div className={`${styles.cycle} arrive`} style={{ "--n": 6 }} role="group" aria-label="How a change is tried">
        <svg viewBox="0 0 1000 400" preserveAspectRatio="none" aria-hidden="true">
          <defs><linearGradient id="stream" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="1000" y2="0"><stop offset="0" stopColor="var(--c-line-2)" /><stop offset=".3" stopColor="var(--c-ink)" /><stop offset=".6" stopColor="var(--c-light)" /><stop offset="1" stopColor="var(--c-ink-2)" /></linearGradient></defs>
          <path d="M20 200H400C540 200 520 100 660 100" /><path d="M400 200C540 200 520 300 660 300" />
        </svg>
        <div className={styles.station}><i><Icon name="ask" /></i><div><b>Claude proposes</b><span>new words for a small model</span></div></div>
        <div className={styles.station}><i><b>3</b></i><div><b>Code marks it, three times</b><span>on tasks Claude never saw</span></div></div>
        <div className={styles.ends}>
          <div><i data-gate="">{<Icon name="check" />}</i>{tried && <strong>{number(kept)}</strong>}<div><b>in use</b><span>{undone ? `${undone} undone by you` : "you can undo each"}</span></div></div>
          <div><i><Icon name="cross" /></i>{tried && <strong>{number(refused)}</strong>}<div><b>refused</b><span>did not clearly win</span></div></div>
        </div>
      </div>
      <Behind parts={[
        { name: "Every change, word for word", show: () => <Changes /> },
        { name: "Waiting for you", show: panels([WAITING]) },
        { name: "Lessons", show: () => <Lessons /> },
        { name: "With and without it", show: panels([WITH_AND_WITHOUT, TRIALS]) },
        { name: "Ideas for new skills", show: panels([IDEAS]) },
      ]} />
    </Page>
  );
}
