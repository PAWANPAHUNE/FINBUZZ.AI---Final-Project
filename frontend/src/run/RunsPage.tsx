import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { api } from "../api/client";
import type { RunKind, RunLine } from "../api/types";
import { isOpen } from "../lib/answer";
import { Empty, Failed, Loading } from "../lib/States";
import { useUrlState } from "../lib/useUrlState";
import { MainLink } from "../metal/Main";
import { Page } from "../page/Page";
import { useApprovals } from "./approvals";
import { shortOf, useMissions } from "../gym/missions";
import { Pulse, Ran, Tries } from "./Ran";
import { saysOf, triedOf } from "./tries";
import styles from "./run.module.css";

const LOOK_AGAIN_MS = 5000;
/** Read again while something is at work. The kinds are asked for by name: many services would push the work of agents out. */
const useRuns = (...kinds: RunKind[]) => useQuery({
  queryKey: kinds.length ? ["runs", ...kinds] : ["runs"], queryFn: () => (kinds.length ? api.runsOf(...kinds) : api.runs()),
  refetchInterval: ({ state }) => !!state.data?.some(isOpen) && LOOK_AGAIN_MS,
});

/** What agents did for the person, and what of it waits for them. */
export function JobsPage() {
  const jobs = useRuns("gym", "ask"), missions = useMissions(), all = triedOf(jobs.data ?? [], new Map(missions.data?.map((m) => [m.id, shortOf(m.title)]))), waits = useApprovals().data?.length ?? 0;
  return (
    <Page question="What did my agents do?" title="Earlier jobs" close says={jobs.data && saysOf(all, waits)}
      lead={waits ? <MainLink to="/app/approvals">Answer them</MainLink> : <MainLink to="/app/agents">{jobs.data?.length ? "Give a new job" : "Watch an example"}</MainLink>}>
      {jobs.isPending && <Loading what="Reading their jobs" />}
      {jobs.error && <Failed error={jobs.error} again={() => void jobs.refetch()} />}
      {jobs.data?.length === 0 && <Empty title="No job yet."><p>Each job and each question of yours is kept here, with every step, so that you can watch it again.</p></Empty>}
      {!!jobs.data?.length && <Tries jobs={all} />}
    </Page>
  );
}

/** A run may end without a fault and without an answer. Both are said. */
export function endedOf(runs: Pick<RunLine, "status" | "state">[]): string {
  const failed = runs.filter((r) => r.status === "failed").length, empty = runs.filter((r) => r.status === "done" && r.state === "No answer").length;
  if (!runs.length) return "Nothing of this kind yet.";
  if (!failed && !empty) return `The newest ${runs.length}, and none failed.`;
  return `Of the newest ${runs.length}, ${[failed && `${failed} failed`, empty && `${empty} found no answer`].filter(Boolean).join(" and ")}. Each says why.`;
}

const GROUPS: { name: string; key: string; kinds: RunKind[] }[] = [
  { name: "All", key: "", kinds: [] },
  { name: "Jobs and questions", key: "asked", kinds: ["gym", "ask"] },
  { name: "Services", key: "services", kinds: ["service"] },
  { name: "Workflows", key: "workflows", kinds: ["workflow"] },
];

/** Everything that ran, also the services that a page asked. The server gives the newest fifty. */
export function RunsPage() {
  const [chosen, choose] = useUrlState("show"), group = GROUPS.find((g) => g.key === chosen) ?? GROUPS[0]!;
  const runs = useRuns(...group.kinds);
  return (
    <Page question="What has run so far?" title="All runs" close says={runs.data && endedOf(runs.data)}>
      <div className={`either ${styles.kinds}`} role="group" aria-label="Show">
        {GROUPS.map((g) => <button type="button" key={g.name} aria-pressed={g === group} onClick={() => choose(g.key)}>{g.name}</button>)}
      </div>
      {runs.isPending && <Loading what="Reading what ran" />}
      {runs.error && <Failed error={runs.error} again={() => void runs.refetch()} />}
      {runs.data?.length === 0 && <Empty title="Nothing here yet."><p>Each question and each service you start is kept. <Link to="/app/harness/services" viewTransition>Choose a service</Link>, or <Link to="/app/ask" viewTransition>ask something</Link>.</p></Empty>}
      {(runs.data?.length ?? 0) > 5 && <Pulse runs={runs.data!} />}
      {!!runs.data?.length && <Ran runs={runs.data} kinds={!group.kinds.length} />}
    </Page>
  );
}
