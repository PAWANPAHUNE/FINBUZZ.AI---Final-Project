import { createContext, useContext, useEffect, useId, useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import { api } from "../api/client";
import type { FeatureKey } from "../guide/features";
import type { Effort, Task } from "../api/types";
import { isOpen } from "../lib/answer";
import { Icon } from "../lib/Icon";
import { useRun } from "../lib/useRun";
import { Core } from "../metal/Core";
import { Mark } from "./Mark";
import { sceneNow } from "./scene";
import { silverMarks, silverSays } from "./counts";
import styles from "./silver.module.css";
import { Large } from "./Small";
import { useAfter } from "./useAfter";

export type Job = Pick<Task, "task"> & { agent?: string; effort?: Effort; files?: string[];
  /** The feature it follows, when these words are only an example. The server then writes the job with
   *  what the person typed for this answer. */
  of?: FeatureKey;
};

/** The work of the agents, in one silver line directly under the figure and its sentence: who worked,
 *  what came of the checks, and two presses. *Watch it work* opens the run view in place and plays it
 *  again; *Give this to an agent* opens the job, already filled in. While `id` still runs, the same line
 *  says each step as it happens. `works`: what to say before the run has a number. */
export function Silver({ id, job, works = "Starting" }: { id: string; job?: Job | undefined; works?: string }) {
  const story = useQuery({ queryKey: ["story", id], queryFn: () => api.story(id), retry: false, enabled: id !== "", refetchOnWindowFocus: false });
  const { run, text } = useRun(story.data && !story.data.run.over ? id : "", { story: true });
  // Who else listens to this run can hear its end first. Then the last of the story is read here.
  const queries = useQueryClient(), late = !!story.data && !story.data.run.over && !!run && !isOpen(run);
  useEffect(() => { if (late) void queries.invalidateQueries({ queryKey: ["story", id] }); }, [late, id, queries]);
  const after = useAfter(job?.of, story.data?.run.over ? id : undefined).job ?? job;
  const [open, setOpen] = useState(""), panel = useId(), watched = open === id && id !== "";
  // Its work is done, so the drop lies still. Only a run that failed goes dull.
  const now = story.data && sceneNow(story.data).core, state = now === "done" ? "rests" : now ?? "reaches";
  const said = story.data, live = !said || !said.run.over, marks = said ? silverMarks(said) : [];
  return (
    <section className={styles.silver} aria-label="How this was worked out" data-silver data-live={live || undefined} data-open={watched || undefined}>
      <div className={styles.line}>
        <span className={styles.flow} aria-hidden="true">
          {marks.map((p) => <span key={p.id} className={styles.mark} title={p.name}><Mark of={p} /></span>)}
          <i />
          <Core size={40} state={state} />
        </span>
        <p className={styles.says} role={live ? "status" : undefined}>{said ? silverSays(said) : story.error ? "This run has no saved story" : works}</p>
        <span className={styles.acts}>
          {said && <button type="button" aria-expanded={watched} aria-controls={panel} onClick={() => setOpen(watched ? "" : id)}>{watched ? "Close" : "Watch it work"}<Icon name="open" /></button>}
          {after && <Link to="/app/agents" state={{ again: after }} title={after.task} viewTransition>Give this to an agent<Icon name="right" /></Link>}
        </span>
      </div>
      <div id={panel} hidden={!watched}>
        {watched && (
          <div className={`${styles.inside} arrive`}>
            <Large story={said!} auto comes writes={text} />
            <p><Link to={`/app/runs/${id}`} viewTransition>The whole record of this run</Link></p>
          </div>
        )}
      </div>
    </section>
  );
}

/** For pictures that draw their own head: the page says which run it is, `SilverHere` puts the line
 *  where the head ends. Outside such a page it is nothing. */
const Work = createContext<Parameters<typeof Silver>[0] | null>(null);
export const SilverOf = ({ children, ...work }: Parameters<typeof Silver>[0] & { children: ReactNode }) => <Work.Provider value={work}>{children}</Work.Provider>;
export function SilverHere() {
  const work = useContext(Work);
  return work && <Silver {...work} />;
}
