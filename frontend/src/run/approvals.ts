import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { Approval, Run } from "../api/types";
import { isOpen } from "../lib/answer";

const LOOK_AGAIN_MS = 5000;

/** Everything that waits for a yes. Another window may answer it, so it is read again. */
export const useApprovals = () => useQuery({ queryKey: ["approvals"], queryFn: api.approvals, refetchInterval: LOOK_AGAIN_MS });

/** What this run asks. Read again with every new step and every change of its state. */
export function useAsked(run: Run | undefined): { asked: Approval[]; known: boolean; error: Error | null } {
  const may = !!run && isOpen(run) && (run.reason_code === "approval" || run.steps.some((s) => s.name === "asked you"));
  const found = useQuery({
    queryKey: ["approvals", run?.id, run?.status, run?.steps.length], queryFn: api.approvals,
    enabled: may, refetchInterval: LOOK_AGAIN_MS, placeholderData: keepPreviousData,
  });
  return { asked: may ? found.data?.filter((a) => a.run_id === run.id) ?? [] : [], known: !!found.data && !found.isPlaceholderData, error: may ? found.error : null };
}

/** "1 day 22 hours", in whole steps, so that it never says more than is left. */
export function left(until: string, now: number): string {
  const minutes = Math.floor((new Date(until).valueOf() - now) / 60_000);
  if (minutes < 1) return minutes < 0 ? "" : "less than a minute";
  const many = (n: number, what: string) => `${n} ${what}${n === 1 ? "" : "s"}`;
  const days = Math.floor(minutes / 1440), hours = Math.floor(minutes / 60) % 24;
  if (days) return [many(days, "day"), hours && many(hours, "hour")].filter(Boolean).join(" ");
  return hours ? [many(hours, "hour"), minutes % 60 && many(minutes % 60, "minute")].filter(Boolean).join(" ") : many(minutes, "minute");
}
