import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { Link } from "react-router";
import { api } from "../api/client";
import type { Agent } from "../api/types";
import { AGENT_CHECK, AGENT_READS } from "../guide/behind";
import { isOpen } from "../lib/answer";
import { number } from "../lib/figures";
import { Failed } from "../lib/States";
import { MainLink } from "../metal/Main";
import { Behind, Steps } from "../page/Feature";
import { Page } from "../page/Page";
import { useApprovals } from "../run/approvals";
import { Fence, type Use } from "./Fence";
import styles from "./harness.module.css";
import { mayOf } from "./may";

/** How agents work here and what they may do: the harness as one picture. Every count is read. */
export function HarnessPage() {
  const agents = useQuery({ queryKey: ["agents"], queryFn: api.agents, staleTime: Infinity });
  const services = useQuery({ queryKey: ["services"], queryFn: api.services, staleTime: Infinity });
  const files = useQuery({ queryKey: ["files"], queryFn: api.files }), models = useQuery({ queryKey: ["models"], queryFn: api.models });
  const jobs = useQuery({ queryKey: ["runs", "gym"], queryFn: () => api.runsOf("gym") });
  const about = useQuery({ queryKey: ["shell"], queryFn: api.shell }), asked = useApprovals();
  const may = useMemo(() => mayOf(agents.data ?? []), [agents.data]);
  const last = jobs.data?.[0], works = !!last && isOpen(last), waits = asked.data?.length ?? 0;
  const count = services.data?.reduce((n, s) => n + s.capabilities.length, 0);
  const uses: Use[] = [
    { key: "memory", name: "Memory", says: "what you let them know", icon: "memory", to: "/app/harness/memory" },
    { key: "services", name: "Services", says: count ? number(count) : "", icon: "services", to: "/app/harness/services" },
    { key: "files", name: "Files", says: files.data ? number(files.data.length) : "", icon: "files", to: "/app/harness/files" },
    { key: "models", name: "Models", says: models.data ? number(models.data.limits.length) : "", icon: "guide", to: "/app/harness/models" },
    { key: "sources", name: "Sources", says: "prices, news, rates", icon: "table", to: "/app/settings/sources" },
  ];
  return (
    <Page question="What may my agents do?" title="Harness" close lead={
      waits ? <MainLink to="/app/approvals">Answer them</MainLink>
        : last ? <MainLink to={`/app/agents/${last.id}`}>{works ? "Watch them work" : "Watch their last job"}</MainLink>
        : <MainLink to="/app/agents">Give them a job</MainLink>
    } says={saysOf(waits, about.data?.stop)}>
      {agents.error ? <Failed error={agents.error} again={() => void agents.refetch()} />
        : <Fence uses={uses} asks={may.asks} never={may.never} waits={waits} works={works} agents={agents.data?.length ?? 0} />}
      <Steps steps={[{ name: "Stop all orders", to: "/app/settings/stop" }, { name: "Set my limits", to: "/app/c/risk.set_limits" }, { name: "See every run", to: "/app/harness/runs" }]} />
      <Behind parts={[
        { name: `All ${agents.data?.length ?? ""} agents`, show: () => <Who agents={agents.data ?? []} /> },
        { name: "How they think", show: () => <Thinks /> },
        { name: "How far one job goes", show: () => <Far /> },
        { name: "What none of them can do", show: () => <Never /> },
      ]} />
    </Page>
  );
}

function saysOf(waits: number, stop: string | undefined): string {
  if (waits) return waits === 1 ? "One question of theirs waits for you." : `${waits} questions of theirs wait for you.`;
  if (stop === "stopped") return "Read, calculate, and ask you. All orders are stopped.";
  return "Read and calculate freely. Before they change anything, they ask you.";
}

/** The services an agent may ask to use, as a person says it. */
const ASKS: Record<string, string> = { memory: "your notes", journal: "your journal" };

function Who({ agents }: { agents: Agent[] }) {
  return (
    <ul className={styles.who}>
      {agents.map((a) => {
        const asks = [...new Set(a.asks.map((s) => ASKS[s.split(".")[0]!] ?? s))];
        return (
          <li key={a.id}>
            <Link to="/app/agents" state={{ again: { task: "", agent: a.id } }} viewTransition>
              <b>{a.name}</b><span>{a.does}.</span>
              {(a.private || asks.length > 0) && <em>{[a.private && "Sees what you own", asks.length && `may ask to change ${asks.join(" and ")}`].filter(Boolean).join(", ").replace(/^m/, "M")}</em>}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

/** The six stages of every run, in the words of the run view. */
const THINKS: [string, string][] = [
  ["Context", AGENT_READS[0]!],
  ["Plan", "The agent chooses its next step: a service, a calculation, or another agent to help."],
  ["Work", "Services are code. They fetch and calculate; a model only chooses among them and writes."],
  ["Checks", AGENT_CHECK],
  ["Your yes", "Before it changes something, the run stops and shows you exactly what will be saved."],
  ["Answer", "It says what it found, what is missing, and where each figure comes from."],
];
const Thinks = () => <ol className={styles.steps}>{THINKS.map(([name, says]) => <li key={name}><b>{name}</b><span>{says}</span></li>)}</ol>;

const EFFORTS = { quick: "Quick", normal: "Normal", deep: "Deep" } as const;
function Far() {
  const { data, error, refetch } = useQuery({ queryKey: ["efforts"], queryFn: () => api.efforts(), staleTime: Infinity });
  if (error) return <Failed error={error} again={() => void refetch()} />;
  if (!data) return null;
  return (
    <div className="stack">
      <div className="t-wrap" tabIndex={0} role="region" aria-label="Limits of one job">
        <table className="t">
          <thead><tr><th scope="col">Effort you choose</th><th scope="col" className="n">Calls to a model</th><th scope="col" className="n">Minutes</th><th scope="col" className="n">Pieces of words</th><th scope="col" className="n">Agents that help</th></tr></thead>
          <tbody>{Object.entries(EFFORTS).map(([key, name]) => { const e = data[key as keyof typeof EFFORTS]; return <tr key={key}><th scope="row">{name}</th><td className="n">{number(e?.calls)}</td><td className="n">{number(e?.minutes)}</td><td className="n">{number(e?.tokens)}</td><td className="n">{e?.helpers ? `up to ${e.helpers}` : "none"}</td></tr>; })}</tbody>
        </table>
      </div>
      <p className="quiet">At one of these ends the job stops, and says what it could not finish.</p>
    </div>
  );
}

const NEVER: [string, string][] = [
  ["Send an order", "Finbuzz has no way to send a real order. The stop switch also holds for practice orders."],
  ["Guess your yes", "A yes counts once, for exactly the values you saw. Without an answer nothing is changed."],
  ["Read what is closed", "A figure whose source forbids it, and a file you did not open to models, stay on this computer."],
  ["Go around the rules", "A small program that an agent writes can calculate, but it cannot change a record."],
];
const Never = () => <ul className={styles.steps}>{NEVER.map(([name, says]) => <li key={name}><b>{name}</b><span>{says}</span></li>)}</ul>;
