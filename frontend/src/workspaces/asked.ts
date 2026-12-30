// How a panel comes to its answer: the newest saved one first, with its age, then a new run when
// that one no longer holds. The server knows what is out of date (web/fresh.py) and starts the new
// run itself; what was never asked starts here, at most three of a workspace at a time.
import { useQuery, type QueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, ApiError } from "../api/client";
import type { Capability, Run, RunLine } from "../api/types";
import { answerOf, isOpen } from "../lib/answer";
import { last as lastOf } from "../lib/last";
import type { Given } from "./types";

const AT_ONCE = 3;
const LOOK_MS = 250, LONGEST_LOOK_MS = 3000, PAUSED_MS = 15_000;
/** So often an open page asks whether its answers still hold. */
const HOLDS_MS = 10 * 60_000;

export interface Ask {
  capability: string;
  given: Given;
  /** Seconds. For what changes within a day; everything else is renewed when the server says so. */
  refresh?: number | undefined;
  when?: "press" | "last" | undefined;
}

export interface Asked {
  /** "none": nothing was worked out yet, and only a press starts it. */
  state: "reading" | "missing" | "writes" | "none" | "working" | "failed" | "there";
  run: Run | undefined;
  /** An answer is there, and a newer one is on its way. */
  renewing: boolean;
  /** Why the answer no longer holds, in a sentence. "" while it does. */
  outdated: string;
  error: ApiError | null;
  again: () => void;
}

/** What stands on the page, and what is to take its place. */
interface Kept {
  run: Run | null;
  outdated: string;
  /** The run that makes the newer answer, or `START`: it still has to begin. */
  next: string;
  /** That run waits for a yes or for its model, so it is looked at now and then only. */
  waits: boolean;
}
const START = "start", NOTHING: Kept = { run: null, outdated: "", next: "", waits: false };
/** What somebody pressed for and did not get yet. */
const pressed = new Set<string>();

/** What one service says to these inputs. `null`: do not ask yet. Panels that ask the same share it. */
export function useAsked(ask: Ask | null): Asked {
  const services = useQuery({ queryKey: ["services"], queryFn: api.services, staleTime: Infinity });
  const runs = useQuery({ queryKey: ["runs"], queryFn: api.runs });
  const every = services.data?.flatMap((s) => s.capabilities);
  const held = every?.find((c) => c.id === ask?.capability);
  const last = ask?.when === "last", press = ask?.when === "press";
  const key = ["panel", ask?.capability ?? "", last ? "last" : inOrder(ask?.given ?? {})], name = JSON.stringify(key);
  const query = useQuery<Kept, ApiError>({
    queryKey: key,
    enabled: !!ask && !!held && !held.writes,
    queryFn: async ({ signal, client }) => {
      const now = client.getQueryData<Kept>(key) ?? NOTHING, asked = pressed.has(name);
      if (now.next && now.next !== START && !asked) return newer(now, await follow(now.next, key, client, signal));
      if (!asked && now.next !== START) {
        const found = await saved(ask!, !last && !press);
        if (found.run || last || press) return found;
        if (found.next) return newer(found, await follow(found.next, key, client, signal));
      }
      const leave = await turn(signal);
      try {
        const { id } = await api.start(ask!.capability, ask!.given);
        const run = await follow(id, key, client, signal);
        return asked || !now.run ? { ...NOTHING, run } : newer(now, run);
      } finally {
        pressed.delete(name);
        leave();
      }
    },
    staleTime: Infinity, gcTime: Infinity, retry: false, refetchOnWindowFocus: false,
    refetchInterval: ({ state: { data, status } }) => {
      if (!data || status === "error") return false;
      if (data.next) return data.waits ? PAUSED_MS : 1;
      return data.run && !last && !press ? HOLDS_MS : false;
    },
  });
  // Two panels that share this answer may both ask: that is one run.
  const look = () => void query.refetch({ cancelRefetch: false });
  // What could not be read is read again. Only over what is there a press starts it anew.
  const again = () => { if (query.data && !last) pressed.add(name); look(); };
  // A record was changed since it was read, or a form worked it out again: then it is read once more.
  const changed = Math.max(lastWrite(runs.data, every), last ? lastRun(runs.data, ask.capability) : 0);
  useEffect(() => { if (query.isFetched && changed > query.dataUpdatedAt - SLACK_MS) look(); }, [changed]);
  const { run, outdated = "", next = "" } = query.data ?? {};
  const state = !ask || services.isPending ? "reading"
    : services.error ? "failed"
    : !held ? "missing"
    : held.writes ? "writes"
    : run ? "there"
    : query.error ? "failed"
    : query.isFetching || query.isPending || next ? "working" : "none";
  return {
    state, run: run ?? undefined, outdated, renewing: !!run && (!!next || (query.isFetching && pressed.has(name))),
    error: query.error ?? (services.error as ApiError | null), again: services.error ? () => void services.refetch() : again,
  };
}
/** The clock of the page and the end of a run may differ by the time that one request takes. */
const SLACK_MS = 1000;

/** What a run says while it works, for a panel that has nothing else to show. */
export function useProgress(ask: Ask | null): string {
  const key = ["panel", ask?.capability ?? "", inOrder(ask?.given ?? {})];
  const { data } = useQuery<string>({ queryKey: [...key, "says"], queryFn: () => "", enabled: false });
  return data ?? "";
}

/** True after so long: then a panel says that this takes a while. */
export function useLong(on: boolean, ms: number): boolean {
  const [long, setLong] = useState(false);
  useEffect(() => {
    setLong(false);
    if (!on) return;
    const later = setTimeout(() => setLong(true), ms);
    return () => clearTimeout(later);
  }, [on, ms]);
  return long;
}

/** When a record was changed last. A change may wait a night for its yes, so its end counts. */
const lastWrite = (runs: RunLine[] | undefined, every: Capability[] | undefined): number => {
  const writes = new Set(every?.filter((c) => c.writes).map((c) => c.id));
  return newest(runs?.filter((r) => writes.has(r.ref) && r.has_answer));
};
const lastRun = (runs: RunLine[] | undefined, capability: string) => newest(runs?.filter((r) => r.ref === capability && r.has_answer));
const newest = (runs: RunLine[] = []) => Math.max(0, ...runs.map((r) => Date.parse(r.created_at) + Number(r.seconds ?? 0) * 1000));

// ---------- Three at a time ----------

let running = 0;
const line: (() => void)[] = [];

async function turn(signal: AbortSignal): Promise<() => void> {
  signal.throwIfAborted();
  if (running >= AT_ONCE) {
    await new Promise<void>((go, stop) => {
      line.push(go);
      signal.addEventListener("abort", () => {
        const at = line.indexOf(go);
        if (at >= 0) { line.splice(at, 1); stop(signal.reason as Error); }
      });
    });
  } else running++;
  let left = false;
  return () => {
    if (left) return;
    left = true;
    // The place goes to the next one, so the number stays.
    const next = line.shift();
    if (next) next(); else running--;
  };
}

/** Asks for the run until it is over. A page of twelve panels may not hold twelve open lines: a
 *  browser has six for one address. A run that waits for a model gives its place to the next. */
async function follow(id: string, key: unknown[], client: QueryClient, signal: AbortSignal): Promise<Run> {
  for (let wait = LOOK_MS; ; wait = Math.min(wait * 1.4, LONGEST_LOOK_MS)) {
    const run = await api.run(id);
    if (!isOpen(run) || run.status === "paused") return run;
    // Whoever left the page while this was asked gives the place to the next one.
    signal.throwIfAborted();
    client.setQueryData([...key, "says"], run.progress);
    await new Promise<void>((go, stop) => {
      const later = setTimeout(go, wait);
      signal.addEventListener("abort", () => { clearTimeout(later); stop(signal.reason as Error); }, { once: true });
    });
  }
}

// ---------- The newest saved answer ----------

async function saved(ask: Ask, renew: boolean): Promise<Kept> {
  const any = ask.when === "last";
  const { state, run, outdated, renewing, problems } = await lastOf({ capability: ask.capability, given: any ? {} : ask.given, ...(any && { any_values: true }), ...(renew && { renew }) });
  if (state === "wrong") throw new ApiError(422, problems ?? []);
  // Some sources let their figures be kept for a day only. Then there is nothing to show.
  const shown = run && (state === "there" || run.reason) ? run : null;
  const old = renew && !!shown && !renewing && !!ask.refresh && Date.now() - Date.parse(shown.finished_at ?? shown.created_at) > ask.refresh * 1000;
  return { run: shown, outdated: shown && outdated ? outdated.why : "", next: renewing ?? (old ? START : ""), waits: false };
}

/** Nothing is saved any more: the newest truth and no failed try, as in web/answers.py. */
const GONE = ["no_portfolio", "empty"];
/** The new answer takes the place of the old one. A try that brought none leaves it, with why it no longer holds. */
const newer = (before: Kept, run: Run): Kept => {
  if (isOpen(run)) return { ...before, run: before.run ?? run, next: run.id, waits: true };
  return answerOf(run) || GONE.includes(run.result?.reason_code ?? "") || !before.run || !answerOf(before.run) ? { ...NOTHING, run } : { ...before, next: "", waits: false };
};

/** The day in India. A job of today says it, a panel leaves it out. */
export const today = () => new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Kolkata" });

/** The same inputs give the same text, in whatever order they were written. */
export function inOrder(value: unknown): string {
  return JSON.stringify(value, (_, v: unknown) =>
    typeof v === "object" && v !== null && !Array.isArray(v) ? Object.fromEntries(Object.entries(v).sort(([a], [b]) => (a < b ? -1 : 1))) : v);
}

/** This browser keeps the ids of runs and nothing of their inputs, not even in plain words. */
export function nameOf(key: unknown[]): string {
  let a = 5381, b = 52711;
  for (const c of JSON.stringify(key)) {
    a = Math.imul(a, 33) ^ c.codePointAt(0)!;
    b = Math.imul(b, 31) + c.codePointAt(0)!;
  }
  return `${(a >>> 0).toString(36)}${(b >>> 0).toString(36)}`;
}

/** For the tests: nobody waits. */
export function forget(): void {
  pressed.clear();
  line.length = 0;
  running = 0;
}
