import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, type ApiError } from "../api/client";
import type { Run, Step } from "../api/types";
import type { Story } from "../run/harness";
import { isOpen } from "./answer";

export interface Live {
  run: Run | undefined;
  /** What a model is writing now. Unchecked, and not kept: a saved step takes its place. */
  text: string;
  /** "live": steps arrive by themselves. "again": the connection was lost and is being made anew;
   *  what is on the page is what was saved until then. "over": the run has ended. */
  line: "live" | "again" | "over";
  error: ApiError | null;
}

const AGAIN_MS = 2000;

/** A run as it goes on: what is saved first, then each step as it comes (web/events.py). With
 *  `story`, its whole story comes along with each change and stands under ["story", id]. */
export function useRun(id: string, { story = false } = {}): Live {
  const queries = useQueryClient();
  const [text, setText] = useState("");
  const [lost, setLost] = useState(false);
  const found = useQuery<Run, ApiError>({
    queryKey: ["run", id], queryFn: () => api.run(id),
    // While it is open the events carry everything. An older read could only take a step away.
    refetchOnWindowFocus: false, refetchOnReconnect: false, enabled: id !== "",
  });
  const open = found.data ? isOpen(found.data) : false;

  useEffect(() => {
    if (!open) return;
    const key = ["run", id];
    let source: EventSource | undefined;
    let later: ReturnType<typeof setTimeout> | undefined;
    let gone = false;
    const change = (how: (run: Run) => Run) => {
      // What was asked for before this event is older than the event.
      void queries.cancelQueries({ queryKey: key });
      queries.setQueryData<Run>(key, (run) => run && how(run));
    };
    /** Closes and connects anew. The server then begins with the whole run. */
    const again = () => {
      source?.close();
      if (gone || document.hidden) return;
      setLost(true);
      clearTimeout(later);
      later = setTimeout(listen, AGAIN_MS);
    };
    const read = async (stepId: number) => {
      try {
        const step = await api.step(id, stepId);
        if (!gone) change((run) => ({ ...run, steps: withStep(run.steps, step) }));
      } catch {
        again();
      }
    };
    const end = async () => {
      source?.close();
      try {
        const whole = await api.run(id);
        if (gone) return;
        // The answer and the end come together. This ends the listening.
        change(() => whole);
        if (story) void queries.invalidateQueries({ queryKey: ["story", id] });
        // Something may wait for a yes now, or no longer.
        void queries.invalidateQueries({ queryKey: ["shell"] });
      } catch {
        again();
      }
    };
    const listen = () => {
      source = new EventSource(api.eventsAddress(id) + (story ? "?harness=true" : ""));
      const on = <T,>(name: string, then: (data: T) => void) =>
        source!.addEventListener(name, (event) => then(JSON.parse((event as MessageEvent<string>).data) as T));
      on<Run>("state", (run) => {
        setLost(false);
        setText(run.partial);
        // A run that ended meanwhile is read at `done`, which follows at once.
        if (isOpen(run)) change(() => run);
      });
      on<{ id: number }>("step", (step) => {
        setText("");
        void read(step.id);
      });
      on<Pick<Run, "status">>("status", (now) => {
        if (isOpen(now)) change((run) => ({ ...run, ...now }));
      });
      on<{ whole?: string; more?: string }>("text", ({ whole, more = "" }) => setText((now) => whole ?? now + more));
      if (story) on<Story>("harness", (whole) => queries.setQueryData<Story>(["story", id], whole));
      on("done", () => void end());
      source.onerror = () => {
        // The browser tries again by itself, but not after an answer such as 503.
        if (source?.readyState === EventSource.CLOSED) again();
        else setLost(true);
      };
    };
    // A browser holds six connections to one address. A page that nobody sees gives its own back.
    const seen = () => {
      clearTimeout(later);
      source?.close();
      if (!document.hidden) listen();
    };
    document.addEventListener("visibilitychange", seen);
    seen();
    return () => {
      gone = true;
      document.removeEventListener("visibilitychange", seen);
      clearTimeout(later);
      source?.close();
      setLost(false);
      setText("");
    };
  }, [id, open, story, queries]);

  return { run: found.data, text, error: found.error, line: found.data && !open ? "over" : lost || found.error ? "again" : "live" };
}

function withStep(steps: Step[], one: Step): Step[] {
  return steps.some((s) => s.id === one.id) ? steps : [...steps, one].sort((a, b) => a.id - b.id);
}
