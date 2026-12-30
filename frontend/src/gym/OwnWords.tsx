import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState, type FormEvent } from "react";
import { useNavigate } from "react-router";
import { api } from "../api/client";
import type { Effort, Task } from "../api/types";
import { useAttach } from "../ask/useAttach";
import { gym } from "../guide/agents";
import { number } from "../lib/figures";
import { Icon } from "../lib/Icon";
import { Main } from "../metal/Main";
import styles from "./gym.module.css";

const GENERAL = "master-orchestrator";
const MOST_LETTERS = 4000;
const EFFORTS: { id: Effort; name: string }[] = [{ id: "quick", name: "Quick" }, { id: "normal", name: "Normal" }, { id: "deep", name: "Deep" }];

/** A job in the person's own words. Who works on it, and how much, is chosen; it can be changed. */
export function OwnWords({ again }: { again: Partial<Task> | undefined }) {
  const queries = useQueryClient(), go = useNavigate(), id = useId();
  const [task, setTask] = useState(again?.task ?? "");
  const [effort, setEffort] = useState<Effort>(again?.effort ?? "normal");
  const [agent, setAgent] = useState(again?.agent ?? GENERAL);
  const [engine, setEngine] = useState<NonNullable<Task["engine"]>>(again?.engine ?? "auto");
  const [limits, setLimits] = useState(again?.limits?.join("\n") ?? "");
  const [programs, setPrograms] = useState(again?.programs ?? false);
  const attach = useAttach(again?.files);
  const agents = useQuery({ queryKey: ["agents"], queryFn: api.agents, staleTime: Infinity });
  const costs = useQuery({ queryKey: ["efforts", agent], queryFn: () => api.efforts(agent), staleTime: Infinity });
  const chosen = agents.data?.find((a) => a.id === agent);
  const start = useMutation({
    mutationFn: async () => api.gym({
      task: task.trim(), effort, agent, engine, programs, files: await attach.collect(),
      limits: limits.split("\n").map((l) => l.trim()).filter(Boolean),
    }),
    onSuccess: ({ id: run }) => { void queries.invalidateQueries({ queryKey: ["runs"] }); void go(`/app/agents/${run}`, { viewTransition: true }); },
  });
  const send = (event: FormEvent) => { event.preventDefault(); if (task.trim() && !start.isPending) start.mutate(); };
  return (
    <form className={styles.give} onSubmit={send}>
      <div className="field">
        <label className="label" htmlFor={`${id}-task`}>What should be done?</label>
        <textarea
          id={`${id}-task`} className="input" rows={6} required maxLength={MOST_LETTERS} value={task} placeholder={`Such as: ${gym.agent.task}`} onChange={(e) => setTask(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) send(e); }}
        />
      </div>
      {start.error && <p className="fault" role="alert"><Icon name="alert" />The job was not taken. {start.error.message}</p>}
      <div className={styles.start}><Main type="submit" doing={start.isPending ? "works" : "rests"} works="Giving it away" disabled={!task.trim()}>Start</Main><span className="quiet">{chosen?.name ?? "Lead agent"} leads. You see every step.</span></div>
      {attach.boxes}
      <details className="fold" open={(!!again && (!!again.limits?.length || !!again.programs)) || undefined}>
        <summary>Choose who works on it, and the rules<Icon name="open" /></summary>
        <div className={styles.more}>
          <div className="field">
            <label htmlFor={`${id}-agent`}>Who leads</label>
            <span className="select">
              <select id={`${id}-agent`} className="input" value={agent} onChange={(e) => setAgent(e.target.value)} aria-describedby={`${id}-does`}>
                {agents.data?.map((a) => <option key={a.id} value={a.id}>{a.name}</option>) ?? <option value={agent}>Lead agent</option>}
              </select>
              <Icon name="open" />
            </span>
            <span className="help" id={`${id}-does`}>{chosen ? `${chosen.does.replace(/\.$/, "")}.` : agents.error && "The list of agents could not be read."}{chosen?.private && " It works with private details."}</span>
          </div>
          <fieldset className="field">
            <legend className="label">Effort</legend>
            <div className="either">{EFFORTS.map((e) => <label key={e.id}><input type="radio" name={`${id}-effort`} value={e.id} checked={effort === e.id} onChange={() => setEffort(e.id)} />{e.name}</label>)}</div>
            <span className="help">{costs.data ? atMost(costs.data[effort]) : costs.error ? "Its limits could not be read" : "Reading its limits"}</span>
          </fieldset>
          <div className="field">
            <label htmlFor={`${id}-engine`}>Engine</label>
            <span className="select">
              <select id={`${id}-engine`} className="input" value={engine} onChange={(e) => setEngine(e.target.value as typeof engine)}>
                <option value="auto">Let Finbuzz choose</option><option value="groq">Groq with Deep Agents</option><option value="claude">Claude</option>
              </select>
              <Icon name="open" />
            </span>
          </div>
          <div className="field">
            <label htmlFor={`${id}-limits`}>Rules that must hold, one on each line</label>
            <textarea id={`${id}-limits`} className="input" rows={2} value={limits} onChange={(e) => setLimits(e.target.value)} />
          </div>
          <label className="tick"><input type="checkbox" checked={programs} onChange={(e) => setPrograms(e.target.checked)} /><span>The agent may write a small program. On trial, in a closed box without internet.</span></label>
        </div>
      </details>
    </form>
  );
}

/** What an effort can use at most, so that it is seen before it is chosen. */
function atMost(c: Record<string, number>): string {
  const most = [number(c.calls, "model calls"), number(c.tokens, "tokens"), number(c.minutes, "minutes")].join(", ");
  return `At most ${most}${c.helpers ? `, up to ${number(c.helpers, c.helpers === 1 ? "helper" : "helpers")}` : ""}`;
}
