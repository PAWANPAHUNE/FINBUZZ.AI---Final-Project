import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";
import { api } from "../api/client";
import type { Run } from "../api/types";
import { Band } from "../lib/States";
import { Block } from "../shell/Sheet";

interface Mark { good: boolean; right: string }
const MOST = 2000;

/** Was the answer right? A wrong one becomes a question in the exam of the agents. */
export function MarkIt({ run }: { run: Run }) {
  const queries = useQueryClient();
  const id = useId();
  const key = ["mark", run.id];
  // Only what was pressed since the app was opened: no route tells an earlier mark.
  const { data: mark } = useQuery<Mark | null>({ queryKey: key, queryFn: () => null, staleTime: Infinity, gcTime: Infinity });
  const [right, setRight] = useState("");
  const send = useMutation({
    mutationFn: (sent: Mark) => api.mark(run.id, sent.good, sent.right),
    onSuccess: (_, sent) => queries.setQueryData(key, sent),
  });
  return (
    <Block margin={<><p>A wrong answer, with the right one, becomes a question in the exam for the agents.</p><p>A mark from an earlier visit is not shown here. A new one takes its place.</p></>}>
      <h2>Was it right?</h2>
      {send.error && <Band tone="loss"><p><strong>The mark was not kept.</strong> {send.error.message}.</p></Band>}
      <div className="field">
        <label htmlFor={id}>If it is wrong, what is right?</label>
        <textarea id={id} className="input" rows={2} maxLength={MOST} value={right} onChange={(e) => setRight(e.target.value)} />
        <span className="help">You can leave this empty.</span>
      </div>
      <div className="row">
        <button type="button" className="button second" disabled={send.isPending} onClick={() => send.mutate({ good: true, right: "" })}>It is right</button>
        <button type="button" className="button second" disabled={send.isPending} onClick={() => send.mutate({ good: false, right: right.trim() })}>It is wrong</button>
        <span role="status">{mark && <>You marked it <span className="yours">{mark.good ? "right" : "wrong"}</span>.{mark.right && <> Right is: <span className="yours">{mark.right}</span></>}</>}</span>
      </div>
    </Block>
  );
}

export const canMark = (run: Run | undefined): run is Run =>
  !!run && run.status === "done" && ["ask", "gym"].includes(run.kind) && !!run.result?.payload;
