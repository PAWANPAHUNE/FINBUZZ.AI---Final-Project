import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, type ReactNode } from "react";
import { Link } from "react-router";
import { api, ApiError } from "../api/client";
import type { Run as Kept } from "../api/types";
import { isOpen } from "../lib/answer";
import { Failed, Loading } from "../lib/States";
import { useRun } from "../lib/useRun";
import { Large, Small } from "./Small";
import type { Shown } from "./View";

/** How a run was done, for every kind of run and at every moment of it: live, waiting for a yes,
 *  finished, stopped or failed. `small` is one line under a result that opens on a press; without
 *  it, the large picture of the Agent Gym. Both draw the saved story and nothing else. */
export function Run({ id, small = false, old, ...shown }: Shown & {
  id: string; small?: boolean;
  /** What stands here for a run of an older Finbuzz, which has steps but no story. */
  old?: ReactNode;
}) {
  const story = useQuery({ queryKey: ["story", id], queryFn: () => api.story(id), retry: false, enabled: id !== "", refetchOnWindowFocus: false });
  const { text } = useRun(story.data && !story.data.run.over ? id : "", { story: true });
  // The story can say that it is over before the run was read with its answer: listening stops then,
  // and what was heard until now is older. It is read once more.
  const queries = useQueryClient(), over = story.data?.run.over ?? false;
  useEffect(() => {
    const key = ["run", id], held = queries.getQueryData<Kept>(key);
    if (over && held && isOpen(held)) void queries.invalidateQueries({ queryKey: key });
  }, [over, id, queries]);
  if (!story.data) {
    if (!story.error) return small ? null : <Loading what="Reading the run" />;
    // A run of an older Finbuzz has no story. Its steps are still there.
    if (small || (story.error instanceof ApiError && story.error.status === 404)) return old ?? <p><Link to={`/app/runs/${id}`} viewTransition>The record of this run</Link></p>;
    return <Failed error={story.error} again={() => void story.refetch()} />;
  }
  return small ? <Small story={story.data} /> : <Large key={id} story={story.data} writes={text} {...shown} />;
}
