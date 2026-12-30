import { Link } from "react-router";
import type { RunLine } from "../api/types";
import { moment } from "../lib/figures";
import { Icon, type IconName } from "../lib/Icon";
import { isJob } from "./jobs";
import { took } from "./story";
import styles from "./run.module.css";

export const KIND: Record<RunLine["kind"], string> = {
  ask: "Question", gym: "Task", service: "Service", workflow: "Workflow", exam: "Exam of a model", improve: "Improvement",
};

/** A task opens in the Gym, everything else as a run. */
export const pageOf = (run: Pick<RunLine, "id" | "kind" | "ref">) => `/app/${isJob(run) ? "agents" : "runs"}/${run.id}`;

/** done with an answer, at work, waiting, failed or stopped: the sign beside the words. */
export function signOf(run: Pick<RunLine, "status" | "has_answer" | "kind">): { icon: IconName; look: string } {
  if (["queued", "running"].includes(run.status)) return { icon: "clock", look: "" };
  if (run.status === "paused") return { icon: "clock", look: "doubt" };
  if (run.status === "failed") return { icon: "cross", look: "loss" };
  if (run.status === "cancelled") return { icon: "stop", look: "" };
  return run.has_answer || ["exam", "improve"].includes(run.kind) ? { icon: "check", look: "gain" } : { icon: "broken", look: "doubt" };
}

/** Runs, one line each. */
export function RunLines({ runs }: { runs: RunLine[] }) {
  return (
    <ul className="lines">
      {runs.map((r) => {
        const { icon, look } = signOf(r);
        const seconds = r.seconds === null ? "" : took(Number(r.seconds) * 1000);
        return (
          <li key={r.id}>
            <Link className={`line ${styles.runLine}`} to={pageOf(r)} viewTransition>
              <Icon name={icon} className={look} />
              <span>
                <span className={styles.name}>{r.title}</span>
                <small>{[r.state, KIND[r.kind], r.models].filter(Boolean).join(", ")}{r.reason && r.status !== "done" ? `. ${r.reason}` : ""}</small>
              </span>
              <span className="when">{moment(r.created_at)}{seconds && <span><span className="sr">, took </span>{seconds}</span>}</span>
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
