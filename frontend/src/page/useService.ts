import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useMemo, useState } from "react";
import { api } from "../api/client";
import type { Answer, Form, Run } from "../api/types";
import { typedFrom, type Sent } from "../capability/typed";
import { answerOf, isOpen } from "../lib/answer";
import { useRun } from "../lib/useRun";
import { useUrlState } from "../lib/useUrlState";
import type { Doing } from "../metal/Main";

export interface Working {
  /** The boxes, filled with what the person saved, or with the example. */
  form: Form | undefined;
  /** What was typed for the answer that stands on the page, box by box. */
  given: Sent | undefined;
  run: Run | undefined;
  answer: Answer | null;
  doing: Doing;
  /** The run that was started last and goes on, before anything of it was read. */
  starting: string;
  /** The answer that stands here no longer holds, and this run makes the newer one. "" when none does. */
  renews: string;
  error: Error | null;
  /** Starts it. What was typed goes as text by the path of its box; the server reads the figures. */
  start: (sent: Sent, more?: { example?: boolean; mine?: boolean; explain?: boolean }) => void;
}

/** One service on a page: its form, a start, its work as it goes on, its answer. The address keeps
 *  the run (`?result=`), so that back, forward and a reload show the same answer. Two services on
 *  one page need two names. `last`: the run to show when the address has none, such as the newest
 *  saved one. `renewing`: the run that makes a newer answer to it. It takes its place by itself. */
export function useService(id: string, { example = true, link = {}, name = "result", last = "", renewing = "" }: { example?: boolean; link?: Record<string, string>; name?: string; last?: string; renewing?: string } = {}): Working {
  const queries = useQueryClient();
  const [kept, keep] = useUrlState(name), [begun, setBegun] = useState("");
  const newer = useRun(kept ? "" : renewing).run, came = !!newer && !isOpen(newer) && !!answerOf(newer);
  const at = kept || (came ? newer.id : last);
  // Asked again on each visit: what the person saved since stands in the boxes.
  const form = useQuery({ queryKey: ["form", id, link, example], queryFn: () => api.form(id, example, link), staleTime: Infinity, refetchOnMount: "always" });
  const { run, error, line } = useRun(at);
  const press = useMutation({
    mutationFn: ({ sent, more }: { sent: Sent; more: { example?: boolean; mine?: boolean; explain?: boolean } }) => api.submit(id, sent, more),
    onSuccess: (made) => {
      setBegun(made.id);
      keep(made.id);
      void queries.invalidateQueries({ queryKey: ["runs"] });
    },
  });
  // The same object as long as it is the same answer: a picture may hold on to it.
  const answer = useMemo(() => (run && !isOpen(run) ? answerOf(run) : null), [run]);
  const works = press.isPending || (!!run && isOpen(run) && line !== "over") || (!!begun && begun === at && !run && !error);
  const start = useCallback<Working["start"]>((sent, more = {}) => press.mutate({ sent, more }), [press.mutate]);
  const refusal = run && !isOpen(run) && !answer ? new Error(run.reason || run.state) : null;
  return {
    form: form.data, run, answer, start,
    given: run && form.data && run.ref === id ? typedFrom(form.data.fields, run.input.given as Record<string, unknown>, form.data.schema) : undefined,
    starting: press.isPending ? "" : works ? at : "",
    renews: newer && isOpen(newer) ? newer.id : "",
    doing: works ? "works" : press.error || refusal ? "refused" : answer ? "done" : "rests",
    error: press.error ?? form.error ?? error ?? refusal,
  };
}
