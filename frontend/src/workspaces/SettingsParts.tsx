import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { Link } from "react-router";
import { api } from "../api/client";
import type { Models, Schedule } from "../api/types";
import { day, figure, moment, number, percent } from "../lib/figures";
import { Icon, type IconName } from "../lib/Icon";
import { modelName } from "../lib/models";
import { Band, Failed, Loading } from "../lib/States";
import { rowsOf, words } from "./cells";
import { sentence } from "./Panels";
import type { Drawn } from "./types";
import styles from "./workspaces.module.css";

// ---------- Models ----------

const PAID: Record<string, string> = { free: "Free Groq account", plan: "Your Claude plan", paid: "Paid" };
const EXAMS = ["sort_extract", "structured", "explain", "check"];

export function WhoDoesWhat() {
  const { data, error, refetch } = useQuery({ queryKey: ["models"], queryFn: api.models });
  if (error) return <Failed error={error} again={() => void refetch()} />;
  if (!data) return <Loading what="Reading the models" />;
  return (
    <>
      {!data.worker_alive && <Band tone="loss"><p><strong>The background worker does not run.</strong> Nothing that takes a run will finish until it does.</p></Band>}
      <h2>Who does what</h2>
      <p className="quiet">The first model does the work. The next one steps in when it cannot. A model that failed the exam is skipped.</p>
      <Rows name="Who does what" heads={["Work", "Models, in order"]}>
        {data.classes.map((c) => (
          <tr key={c.name}>
            <th scope="row">{c.means}</th>
            <td><ol className={styles.models}>{c.models.map((m) => <li key={m.id}><span>{modelName(m.id)}</span> <Exam exam={m.exam} /></li>)}</ol></td>
          </tr>
        ))}
      </Rows>
      <StartExam models={data} />
    </>
  );
}

function Exam({ exam }: { exam: Record<string, unknown> | null }) {
  if (!exam) return <span className="small quiet">no exam yet</span>;
  const passed = exam.passed === true;
  return <Link to={`/app/runs/${String(exam.run_id)}`} viewTransition className={`chip ${passed ? "gain" : "loss"}`}><Icon name={passed ? "check" : "cross"} />{passed ? "Passed" : "Failed"} {day(String(exam.at ?? ""))}</Link>;
}

function StartExam({ models }: { models: Models }) {
  const queries = useQueryClient();
  const [work, setWork] = useState("all");
  const start = useMutation({ mutationFn: () => api.press("/exams", { task_class: work }), onSuccess: () => queries.invalidateQueries({ queryKey: ["runs"] }) });
  return (
    <div className={styles.question}>
      <h3>Hold an exam</h3>
      <p className="quiet">The full exam uses about half of a day’s free Groq requests and some of your Claude plan, and takes about ten minutes. 25 Groq requests always stay free for your own questions.</p>
      <div className="row">
        <label htmlFor="exam">For</label>
        <span className="select">
          <select className="input" id="exam" value={work} onChange={(e) => setWork(e.target.value)}>
            <option value="all">Every kind of work</option>
            {models.classes.filter((c) => EXAMS.includes(c.name)).map((c) => <option key={c.name} value={c.name}>{c.means}</option>)}
          </select>
          <Icon name="open" />
        </span>
        <button type="button" className="button second" disabled={start.isPending} onClick={() => start.mutate()}>Start the exam</button>
      </div>
      {start.isSuccess && <p role="status">It has started. <Link to="/app/harness/runs" viewTransition>Look at it under Earlier runs</Link></p>}
      {start.isError && <Band tone="loss"><p><strong>It did not start.</strong> {sentence(start.error.message)}</p></Band>}
    </div>
  );
}

export function LimitsLeft() {
  const { data } = useQuery({ queryKey: ["models"], queryFn: api.models });
  if (!data) return null;
  return (
    <>
      <h2>What is left</h2>
      <Rows name="What is left" heads={["Model", "Paid by", "Left"]}>
        {data.limits.map((m) => <tr key={`${m.provider} ${m.model}`}><th scope="row">{modelName(m.model)}</th><td>{PAID[m.basis] ?? m.basis}</td><td><Left of={m} /></td></tr>)}
      </Rows>
      {data.speed.length > 0 && (
        <>
          <h2>The last seven days</h2>
          <Rows name="The last seven days" heads={["Work", "Model", "Calls", "Usual time", "Tokens"]} figures={2}>
            {data.speed.map((s, n) => (
              <tr key={n}>
                <th scope="row">{data.classes.find((c) => c.name === s.task_class)?.means ?? figure(s.task_class)}</th><td>{modelName(String(s.model))}</td>
                <td className="n">{number(s.calls)}</td><td className="n">{number(s.seconds, "s")}{s.slow === true && <> <span className="chip doubt">Slow</span></>}</td><td className="n">{number(s.tokens)}</td>
              </tr>
            ))}
          </Rows>
        </>
      )}
    </>
  );
}

function Left({ of: m }: { of: Models["limits"][number] }) {
  const used = m.plan_used as { five_hour?: number; seven_day?: number } | null;
  if (m.stopped) return <span className="chip loss">Stopped: {String(m.stopped)}</span>;
  if (m.off) return <span className="chip doubt">{m.off.replace(/^./, (l) => l.toUpperCase())}</span>;
  if (m.rests_until) return <>Rests until {moment(m.rests_until)}</>;
  if (used) return <>{percent(Math.round((used.five_hour ?? 0) * 100))} of five hours used, {percent(Math.round((used.seven_day ?? 0) * 100))} of the week</>;
  if (m.requests_left !== null) return <>about {number(m.requests_left)} of {number(m.requests_limit)} requests a day</>;
  return <span className="quiet">not used yet</span>;
}

function Rows({ name, heads, figures = Infinity, children }: { name: string; heads: string[]; figures?: number; children: ReactNode }) {
  return (
    <div className="t-wrap" tabIndex={0} role="region" aria-label={name}>
      <table className="t" aria-label={name}>
        <thead><tr>{heads.map((h, n) => <th scope="col" key={h} className={n >= figures ? "n" : undefined}>{h}</th>)}</tr></thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

// ---------- Sources ----------

const SOURCE_STATES: Record<string, [string, IconName]> = { works: ["gain", "check"], resting: ["doubt", "clock"], off: ["", "stop"], "your files": ["", "files"] };
const SWITCHED = "Off until you switch it on";

/** No service says which switch a source has, so the switches stay on the plain page. */
export function Sources({ answer }: Pick<Drawn, "answer">) {
  return (
    <div className="t-wrap tall" tabIndex={0} role="region" aria-label="Sources">
      <table className="t" aria-label="Sources">
        <thead><tr><th scope="col">Source</th><th scope="col">State</th><th scope="col">Gives</th><th scope="col">Last answer</th><th scope="col">Models may read it</th></tr></thead>
        <tbody>
          {rowsOf(answer, "Sources").map((r) => {
            const [tone, icon] = SOURCE_STATES[words(r.State)] ?? ["", "todo"], terms = words(r.Terms);
            return (
              <tr key={words(r.Source)}>
                <th scope="row">{terms.startsWith("https://") ? <a href={terms} target="_blank" rel="noreferrer noopener">{words(r.Source)}<span className="sr">, its terms</span></a> : words(r.Source)}</th>
                <td><span className={`chip ${tone}`}><Icon name={icon} />{words(r.State).replace(/^./, (c) => c.toUpperCase())}</span></td>
                <td className={styles.long}>{words(r.Gives)}{r.Why && <><br /><span className="quiet">{sentence(words(r.Why))}</span></>}{words(r.Why).startsWith(SWITCHED) && <> <a href="/sources">Switch it on</a></>}</td>
                <td className={styles.day}>{r["Last answer"] ? moment(words(r["Last answer"])) : <span className="quiet">not yet</span>}</td>
                <td>{r["AI models may read it"] === true ? "yes" : "no"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

// ---------- Schedules ----------

export function Schedules() {
  const { data, error, refetch } = useQuery({ queryKey: ["schedules"], queryFn: api.schedules });
  if (error) return <Failed error={error} again={() => void refetch()} />;
  if (!data) return <Loading what="Reading the schedules" />;
  return <ul className="lines">{data.map((s) => <Job key={s.name} job={s} />)}</ul>;
}

function Job({ job }: { job: Schedule }) {
  const queries = useQueryClient();
  const [at, setAt] = useState(job.at.slice(0, 5));
  const change = useMutation({ mutationFn: (on: boolean) => api.schedule(job.name, on, at), onSuccess: () => queries.invalidateQueries({ queryKey: ["schedules"] }) });
  const last = [...job.days].sort((a, b) => (a.day < b.day ? 1 : -1))[0];
  const moved = at !== job.at.slice(0, 5);
  return (
    <li>
      <div className={`line ${styles.job}`}>
        <Icon name={job.is_on ? "check" : "stop"} className={job.is_on ? "gain" : ""} />
        <div>
          <strong>{job.title}</strong> <span className="quiet">{job.is_on ? `runs at ${job.at.slice(0, 5)} on trading days` : "is off"}</span>
          <p className="small quiet">
            {last ? <>Last: {last.status === "missed" ? "missed" : "ran"} on {day(last.day)}{last.is_late && ", late"}. {last.run_id && <Link to={`/app/c/${job.capability}?result=${last.run_id}`} viewTransition>See it</Link>}</> : "It has not run yet."}
            {job.earliest && ` Not before ${job.earliest}, when the prices of the day are there.`}
          </p>
          {change.isError && <p className="why" role="alert">Nothing was changed. {sentence(change.error.message)}</p>}
        </div>
        <div className="row">
          <label className="sr" htmlFor={`at-${job.name}`}>Time of {job.title}, in India</label>
          <input className={`input ${styles.time}`} id={`at-${job.name}`} type="time" value={at} min={job.earliest || undefined} onChange={(e) => setAt(e.target.value)} />
          {job.is_on && moved && <button type="button" className="button" disabled={change.isPending || !at} onClick={() => change.mutate(true)}>Save the time</button>}
          <button type="button" className="button second" disabled={change.isPending || !at} onClick={() => change.mutate(!job.is_on)}>{job.is_on ? "Switch off" : "Switch on"}<span className="sr">: {job.title}</span></button>
        </div>
      </div>
    </li>
  );
}
