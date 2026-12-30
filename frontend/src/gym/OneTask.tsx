import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { api } from "../api/client";
import type { Run as Kept, RunLine } from "../api/types";
import { Icon } from "../lib/Icon";
import { Band, Failed } from "../lib/States";
import { wantsStill } from "../land/view";
import { Main, MainLink } from "../metal/Main";
import { Run } from "../run/Run";
import { canMark, MarkIt } from "../run/MarkIt";
import { hasAnswer } from "../run/scene";
import { held } from "../run/story";
import { useTitle } from "../shell/Sheet";
import { isJob } from "../run/jobs";
import { useMissions } from "./missions";
import { Verdict } from "./Said";
import { Whole } from "./Whole";
import styles from "./gym.module.css";

const LONG = 64;

/** One job: while it is worked on, the work itself; after it, first what came out. */
export function OneTask({ id }: { id: string }) {
  const queries = useQueryClient();
  const story = useQuery({ queryKey: ["story", id], queryFn: () => api.story(id), retry: false, refetchOnWindowFocus: false });
  const over = story.data?.run.over ?? false, own = !!story.data && isJob({ kind: story.data.run.kind as RunLine["kind"], ref: story.data.run.uses ?? "" });
  const { data: run } = useQuery({ queryKey: ["run", id], queryFn: () => api.run(id), enabled: over, refetchOnWindowFocus: false, refetchOnReconnect: false });
  const missions = useMissions(), mission = missions.data?.find((m) => m.id === story.data?.run.mission), title = mission?.title ?? story.data?.run.title ?? "";
  useTitle(title.slice(0, 60) || "A job");
  // It may have written files, and the lists show how it ended.
  useEffect(() => { if (over) for (const key of ["files", "runs", "missions"]) void queries.invalidateQueries({ queryKey: [key] }); }, [over, queries]);

  const [isRead, setRead] = useState(false), [look, setLook] = useState<{ ref: string; n: number } | null>(null), whole = useRef<HTMLElement>(null);
  const read = () => {
    setRead(!isRead);
    if (!isRead) requestAnimationFrame(() => { whole.current?.scrollIntoView({ block: "start", behavior: wantsStill() ? "auto" : "smooth" }); whole.current?.focus({ preventScroll: true }); });
  };
  if (story.error) return <Failed error={story.error} again={() => void story.refetch()} />;
  if (story.data && !own) return <Band tone="doubt"><p>This is not a job of the Gym. <Link to={`/app/runs/${id}`} viewTransition>Open it</Link></p></Band>;
  const done = !!story.data && over && hasAnswer(story.data), again = run ? { again: held(run.input.given) } : null;

  return (
    <article className={styles.job}>
      <header className={styles.head}>
        <h1 data-long={title.length > LONG || undefined} title={title.length > LONG ? title : undefined}><span className="yours">{title}</span></h1>
        {done && run && <Verdict story={story.data!} run={run} />}
        {over && run && <div className={styles.do}>{done ? <Main onClick={read} aria-expanded={isRead}>{isRead ? "Close the answer" : "Read the whole answer"}</Main> : <MainLink to="/app/agents" state={again}>Give it again</MainLink>}</div>}
      </header>
      <Run id={id} look={look} may={mission?.services} />
      {over && run && (
        <nav className={styles.after} aria-label="What to do next">
          <ul>
            {done && <li><Link to="/app/agents" state={again} viewTransition>Change it and give it again</Link></li>}
            {done && <li><Link to="/app/c/files.check_text" viewTransition>Check it against a document</Link></li>}
            <li><Link to={`/app/runs/${id}`} viewTransition>See the whole record</Link></li>
          </ul>
        </nav>
      )}
      {done && run && <Files run={run} />}
      {done && run && isRead && (
        <section ref={whole} tabIndex={-1} className={`${styles.whole} arrive`} aria-label="The whole answer">
          <Whole run={run} onStep={(ref) => setLook((was) => ({ ref, n: (was?.n ?? 0) + 1 }))} />
          {canMark(run) && <details className="fold"><summary>Was it right? Mark it<Icon name="open" /></summary><MarkIt run={run} /></details>}
        </section>
      )}
    </article>
  );
}

/** What it wrote for you. */
function Files({ run }: { run: Kept }) {
  const files = useQuery({ queryKey: ["files"], queryFn: api.files }), written = files.data?.filter((f) => f.run_id === run.id) ?? [];
  if (!written.length) return null;
  return <div className="row">{written.map((f) => <a className="button second" key={f.id} href={api.fileAddress(f.id)} download><Icon name="download" />{f.name}</a>)}</div>;
}
