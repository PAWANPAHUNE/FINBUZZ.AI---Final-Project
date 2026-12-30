import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import { api } from "../api/client";
import { moment } from "../lib/figures";
import { Icon } from "../lib/Icon";
import { Band, Empty, Failed, Loading } from "../lib/States";
import { sentence } from "./Panels";
import styles from "./workspaces.module.css";

const text = (value: unknown) => (typeof value === "string" ? value : "");
const STATES: Record<string, [string, "check" | "cross" | "clock", string]> = {
  adopted: ["gain", "check", "In use"], rejected: ["", "cross", "Refused"], undone: ["", "clock", "Undone"],
};
/** The kinds of notices, as the server's code names them. */
const plain = (task: unknown) => text(task).replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());
const useImprove = () => useQuery({ queryKey: ["improve"], queryFn: api.improve });

export function Changes() {
  const { data, error, refetch } = useImprove();
  if (error) return <Failed error={error} again={() => void refetch()} />;
  if (!data) return <Loading what="Reading the changes" />;
  return (
    <div className="stack">
      <h2>Changes</h2>
      {!data.changes.length && <Empty title="No change yet."><p>A cycle shows here what it tried, the exact words, and whether it won.</p></Empty>}
      {data.changes.map((c) => <Change key={text(c.id)} change={c} />)}
    </div>
  );
}

function Change({ change: c }: { change: Record<string, unknown> }) {
  const queries = useQueryClient();
  const undo = useMutation({ mutationFn: () => api.press(`/changes/${encodeURIComponent(text(c.id))}`), onSuccess: () => queries.invalidateQueries({ queryKey: ["improve"] }) });
  const [tone, icon, word] = STATES[text(c.status)] ?? ["", "clock", text(c.status)];
  return (
    <article className={styles.idea}>
      <div className="row"><h3>{plain(c.task)}</h3><span className={`chip ${tone}`}><Icon name={icon} />{word}</span></div>
      <p>{sentence(text(c.verdict))}</p>
      <p className="small quiet">{moment(text(c.at))}. <Link to={`/app/runs/${text(c.run_id)}`} viewTransition>See the run</Link></p>
      <details className="fold">
        <summary>Why, and the exact words<Icon name="open" /></summary>
        <div className="stack">
          <p className={styles.exact}>{text(c.why)}</p>
          <div className="two tight"><div><h4>Before</h4><p className={styles.exact}>{text(c.old_text)}</p></div><div><h4>After</h4><p className={styles.exact}>{text(c.new_text)}</p></div></div>
        </div>
      </details>
      {c.status === "adopted" && <p><button type="button" className="button second" disabled={undo.isPending} onClick={() => undo.mutate()}>Undo this change</button></p>}
      {undo.isError && <Band tone="loss"><p><strong>It was not undone.</strong> {sentence(undo.error.message)}</p></Band>}
    </article>
  );
}

export function Lessons() {
  const { data } = useImprove();
  if (!data) return null;
  return (
    <div className="stack">
      <h2>Lessons</h2>
      {!data.lessons.length && <p className="quiet">None yet. A lesson of one kind of work is offered to the next.</p>}
      {data.lessons.map((l) => (
        <article className={styles.idea} key={text(l.id) || text(l.at)}>
          <h3>{plain(l.task)}</h3>
          <p>{text(l.cue)}</p>
          <p className="small quiet">{moment(text(l.at))}. {text(l.run_id) && <Link to={`/app/runs/${text(l.run_id)}`} viewTransition>See the run</Link>}</p>
          <details className="fold"><summary>The lesson, and what was seen<Icon name="open" /></summary><div className="stack"><p className={styles.exact}>{text(l.lesson)}</p><p className={styles.exact}>{text(l.evidence)}</p></div></details>
        </article>
      ))}
    </div>
  );
}
