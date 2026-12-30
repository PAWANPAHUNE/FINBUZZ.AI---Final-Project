import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { Answer, Run } from "../api/types";
import { answerOf, isOpen } from "../lib/answer";

const REST_MS = 260, LOOK_MS = 120, LONGEST_MS = 60_000;

export interface Tried { answer: Answer | null; run: Run | null; working: boolean; wrong: string }
const NOTHING: Tried = { answer: null, run: null, working: false, wrong: "" };

/** What a change would do, worked out by the service as soon as the hand rests. The page itself
 *  works nothing out. A newer change takes the place of an older one. */
export function useTried(portfolio: string, symbol: string, quantity: number): Tried {
  const [now, setNow] = useState<Tried>(NOTHING);
  useEffect(() => {
    if (!symbol || !quantity) return setNow(NOTHING);
    let gone = false;
    setNow((was) => ({ ...was, working: true, wrong: "" }));
    const work = async () => {
      try {
        const { id } = await api.start("portfolio.what_if", { portfolio, changes: [{ symbol, quantity }] });
        for (const until = Date.now() + LONGEST_MS; !gone; await new Promise((go) => setTimeout(go, LOOK_MS))) {
          const run = await api.run(id);
          if (gone) return;
          if (isOpen(run) && Date.now() < until) continue;
          const answer = answerOf(run);
          return setNow(answer ? { answer, run, working: false, wrong: "" } : { ...NOTHING, wrong: run.reason || "There is no answer yet" });
        }
      } catch (error) {
        if (!gone) setNow({ ...NOTHING, wrong: (error as Error).message });
      }
    };
    const later = setTimeout(() => void work(), REST_MS);
    return () => { gone = true; clearTimeout(later); };
  }, [portfolio, symbol, quantity]);
  return now;
}
