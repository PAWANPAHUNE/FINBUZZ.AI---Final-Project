import type { Answer, Run } from "../api/types";

/** The answer of a finished run, or null when there is none: then `run.reason` says why.
 *  The status, the sources and the day stand beside the payload, so they are put back. */
export function answerOf(run: Pick<Run, "result">): Answer | null {
  const { result } = run;
  if (!result?.payload) return null;
  const lists = { facts: [], tables: [], charts: [], notes: [], files: [], data: {} };
  return {
    ...lists, ...result.payload,
    status: result.status, reason_code: result.reason_code, output_class: result.output_class,
    as_of: result.as_of, market: result.market, sources: result.sources,
  } as unknown as Answer;
}

export const isOpen = (run: Pick<Run, "status">) => ["queued", "running", "paused"].includes(run.status);
