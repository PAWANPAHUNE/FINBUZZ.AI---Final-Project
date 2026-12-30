import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { Run } from "../api/types";
import { answerOf, isOpen } from "../lib/answer";

const pause = (ms: number) => new Promise((go) => setTimeout(go, ms));

/** The names of the saved strategies. Read from the newest list there is; a new one is made only when
 *  something was tested or saved after it, so that the saved work does not fill up with lists. */
export function useStrategies(): string[] {
  const found = useQuery({
    queryKey: ["runs", "strategies"], retry: false,
    queryFn: async () => {
      const [lists, tests, saved] = await Promise.all(["strategy.list", "backtest.run", "strategy.save"].map(api.runsFor));
      const list = lists!.find((r) => r.has_answer), since = [tests![0], saved![0]].map((r) => r?.created_at ?? "").sort().at(-1)!;
      const id = list && list.created_at > since ? list.id : (await api.start("strategy.list", {})).id;
      let run: Run = await api.run(id);
      for (let n = 0; n < 20 && isOpen(run); n++) { await pause(250); run = await api.run(id); }
      const all = answerOf(run)?.data?.strategies;
      return Array.isArray(all) ? all.map((s) => String((s as { name?: unknown }).name ?? "")).filter(Boolean) : [];
    },
  });
  return found.data ?? [];
}
