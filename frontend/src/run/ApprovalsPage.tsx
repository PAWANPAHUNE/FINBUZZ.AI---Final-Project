import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import type { Approval } from "../api/types";
import { Gate } from "../harness/Gate";
import { Failed, Loading } from "../lib/States";
import { Behind } from "../page/Feature";
import { Page } from "../page/Page";
import { ApprovalCard } from "./ApprovalCard";
import { useApprovals } from "./approvals";
import styles from "./run.module.css";

/** Everything that waits for a yes, each with exactly what will be done. */
export function ApprovalsPage() {
  const found = useApprovals();
  const said = useRef<HTMLParagraphElement>(null);
  const [answered, setAnswered] = useState<{ yes: boolean; run: string | null; n: number } | null>(null);
  // The question goes away, so the keyboard goes to what came of it.
  useEffect(() => { if (answered) said.current?.focus(); }, [answered]);
  const decided = (asked: Approval, yes: boolean) => setAnswered((now) => ({ yes, run: asked.run_id, n: (now?.n ?? 0) + 1 }));
  const waits = found.data?.length ?? 0, yes = !!answered?.yes;
  return (
    <Page question="What waits for my yes?" title="Waiting for your yes" close says={found.data && (waits ? `${waits === 1 ? "One question" : `${waits} questions`}. A yes counts once, for exactly these values.` : "Nothing. Without your yes, nothing of yours is changed.")}>
      {answered && (
        <p ref={said} tabIndex={-1} role="status" key={answered.n} className={styles.answered}>
          <strong>{yes ? "You said yes. Finbuzz does exactly this." : "You said no. It will not be done."}</strong>{" "}
          {answered.run && <Link to={`/app/runs/${answered.run}`} viewTransition>See how it goes on</Link>}
        </p>
      )}
      {found.isPending && <Loading what="Reading what waits for you" />}
      {found.error && <Failed error={found.error} again={() => void found.refetch()} />}
      {found.data && !waits && (
        <Gate fills={150} open={yes} label={yes ? "The gate is open for the one thing you said yes to" : "Nothing goes through the gate without your yes"}
          from={["An agent", "wants to change something"]} at="Your yes" to={["Your records", "notes, journal, portfolio"]} />
      )}
      {waits > 0 && <div className={styles.waiting}>{found.data!.map((a) => <ApprovalCard key={a.id} asked={a} onDecided={(is) => decided(a, is)} />)}</div>}
      <Behind parts={[{ name: "What a yes means", show: () => (
        <ul className="plain">
          <li>You see what will be done exactly as it is kept, not in the words of a model.</li>
          <li>A yes covers this one question, once.</li>
          <li>A question that nobody answers ends by itself, and is not done.</li>
        </ul>
      ) }]} />
    </Page>
  );
}
