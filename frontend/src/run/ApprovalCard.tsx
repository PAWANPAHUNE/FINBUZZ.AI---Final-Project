import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useId } from "react";
import { Link } from "react-router";
import { api, ApiError } from "../api/client";
import type { Approval } from "../api/types";
import { moment } from "../lib/figures";
import { Band } from "../lib/States";
import { left } from "./approvals";
import { Values } from "./Values";
import { exact } from "./said";
import { useNow } from "./useNow";
import styles from "./run.module.css";

/** One question: word for word what will be done, and the two answers, far from each other.
 *  `inRun`: it stands inside its run already. */
export function ApprovalCard({ asked, inRun = false, onDecided }: {
  asked: Approval; inRun?: boolean; onDecided: (yes: boolean) => void;
}) {
  const queries = useQueryClient();
  const now = useNow(1000);
  const id = useId();
  const rest = left(asked.expires_at, now);
  const decide = useMutation({
    mutationFn: (yes: boolean) => api.decide(asked.id, yes),
    onSuccess: (_, yes) => onDecided(yes),
    onSettled: () => {
      void queries.invalidateQueries({ queryKey: ["approvals"] });
      void queries.invalidateQueries({ queryKey: ["shell"] });
    },
  });
  const late = decide.error instanceof ApiError && decide.error.status === 409;
  const over = !rest || late;
  const says = exact(asked.says);
  // The number of the switch only guards against a second use. It is nothing a person decides.
  const { version: _, ...others } = asked.given as Record<string, unknown>;
  const given = asked.action === "risk.allow_orders" ? others : asked.given;
  const nothing = Object.keys(given).length === 0;
  return (
    <article className={over ? "approval is-over" : "approval"} aria-labelledby={id}>
      <header>
        <strong id={id} className={styles.asks}>{says}</strong>
        <span className="small">{over ? "Ended" : "Ends"} {moment(asked.expires_at)}{rest && !late && <span className="quiet">, in {rest}</span>}</span>
      </header>
      <div className="inside" {...(inRun ? { tabIndex: 0, role: "region", "aria-label": "What you say yes or no to" } : {})}>
        {over && <p>{late ? "This question was answered already, or it got too old. This press changed nothing." : "Nobody answered in time, so it was not done."}</p>}
        {nothing ? <p>This question came without its values. Look at what you entered for this run before you answer.</p> : <><p className="small quiet">These values, exactly as they will be used:</p><Values given={given} /></>}
        <p className="small quiet">
          Asked {moment(asked.asked_at)}.{!inRun && asked.run_id && <> <Link to={`/app/runs/${asked.run_id}`} viewTransition>See the run<span className="sr"> that asks: {says}</span></Link></>}
        </p>
        {decide.error && !late && <Band tone="loss"><p><strong>Your answer did not arrive.</strong> {decide.error.message}. If the question is still here, it was not counted.</p></Band>}
      </div>
      <footer>
        <button type="button" className="button" disabled={over || decide.isPending} aria-describedby={id} onClick={() => decide.mutate(true)}>{decide.isPending && decide.variables ? "Saying yes" : "Yes, do exactly this"}</button>
        <button type="button" className="button second" disabled={over || decide.isPending} aria-describedby={id} onClick={() => decide.mutate(false)}>{decide.isPending && !decide.variables ? "Saying no" : "No"}</button>
      </footer>
    </article>
  );
}
