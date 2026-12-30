import { useQuery } from "@tanstack/react-query";
import { api, ApiError } from "../api/client";
import type { After } from "../api/types";
import type { FeatureKey } from "../guide/features";
import type { Job } from "./Silver";

/** What can follow this answer, as the server says it: only what the person typed stands in the job,
 *  never a figure of the answer. Nothing for an example, whose values are nobody's own. */
export function useAfter(of: FeatureKey | undefined, run: string | undefined): { job: Job | undefined; next: After["next"] } {
  const { data } = useQuery<After | null, ApiError>({
    queryKey: ["after", of, run], enabled: !!of && !!run, staleTime: Infinity, retry: false,
    // 404: the answer is of a service that belongs to no feature.
    queryFn: () => api.after(of!, run!).catch((error: unknown) => { if (error instanceof ApiError && error.status === 404) return null; throw error; }),
  });
  const task = data?.agent_task;
  return {
    job: task ? { task: task.task, agent: task.role.id, effort: task.effort, files: task.files } : undefined,
    next: data?.next.filter((n) => n.there) ?? [],
  };
}
