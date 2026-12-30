import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate } from "react-router";
import { api, ApiError } from "../api/client";
import type { Task } from "../api/types";
import { gym } from "../guide/agents";
import { Icon } from "../lib/Icon";
import { Failed, Loading } from "../lib/States";
import { Main, MainLink } from "../metal/Main";
import { Focus } from "../page/Page";
import { useAgain } from "../run/again";
import type { Story } from "../run/harness";
import { Run } from "../run/Run";
import { Large } from "../run/Small";
import { hasAnswer } from "../run/scene";
import { took } from "../run/story";
import { useTitle } from "../shell/Sheet";
import { askedOf, filled, shortOf, useMissions, type Box, type Mission } from "./missions";
import { ownJobs } from "../run/jobs";
import { OwnWords } from "./OwnWords";
import { Verdict } from "./Said";
import { useStrongest } from "./strongest";
import { useOff } from "./useOff";
import styles from "./gym.module.css";

const OWN = "own words";
/** What a need is called on the button that leads to it. */
const FIRST: Record<string, string> = { "portfolio.save": "Save a portfolio first", "journal.new_idea": "Write down a trade first" };

/** Give a whole job away. At the left the jobs, at the right an agent at work on one of them. */
export function GiveTask() {
  useTitle("Give a job");
  const { again, key } = useAgain<Partial<Task>>(), missions = useMissions();
  const [open, setOpen] = useState<string | null>(null), [own, setOwn] = useState<Partial<Task> | undefined>(again), [n, setN] = useState(0);
  const start = (task: Partial<Task> | undefined) => { setOwn(task); setN((was) => was + 1); setOpen(OWN); };
  useEffect(() => { if (again) start(again); }, [again, key]);
  const isOff = useOff(), all = missions.data ?? [], shown = open ?? (missions.data ? all[0]?.id ?? OWN : null), chosen = all.find((m) => m.id === shown), isBrought = shown === OWN && !!own?.task;

  return (
    <article className={styles.gym}>
      <header className={styles.asks}>
        <h1><Focus>{gym.question}</Focus></h1>
        {(!isOff || isBrought) && <p className={`${styles.lead} arrive`} style={{ "--n": 5 }}>{isBrought ? "Your job is ready. Read it, then start it." : "Watch every step, then check the answer."}</p>}
        {isOff && <p className={styles.warns}><Icon name="alert" /><span>No AI model can be asked here just now, so a new job would end without an answer. <Link to="/app/harness/models" viewTransition>See why</Link></span></p>}
      </header>
      <section className={styles.jobs} aria-label="Jobs to give away">
        {missions.isPending && <Loading what="Reading the jobs" />}
        {missions.error && <Failed error={missions.error} again={() => void missions.refetch()} />}
        <ul>
          {all.map((m) => (
            <Row key={m.id} name={shortOf(m.title)} isOpen={shown === m.id} onOpen={() => setOpen(m.id)}>
              <Give mission={m} onOwn={start} />
            </Row>
          ))}
          {!missions.isPending && <Row name={all.length ? "Your own words" : "Your job, in your own words"} isOpen={shown === OWN} onOpen={() => setOpen(OWN)} />}
        </ul>
      </section>
      {shown === OWN
        ? <section className={`${styles.own} arrive`} aria-label="Your job"><OwnWords key={n} again={own} /></section>
        : !missions.isPending && <Living names={new Map(all.map((m) => [m.id, shortOf(m.title)]))} wanted={open ? chosen?.last?.run ?? null : null} ready={all.flatMap((m) => m.last?.run ?? [])} />}
    </article>
  );
}

/** One job. Only the chosen one is open, and it cannot be closed: one is always chosen. Your own words
 *  have the large place at the right instead of the picture. */
function Row({ name, isOpen, onOpen, children }: { name: string; isOpen: boolean; onOpen: () => void; children?: ReactNode }) {
  const id = useId();
  return (
    <li data-open={isOpen || undefined}>
      <h2><button type="button" aria-expanded={isOpen} aria-controls={children ? id : undefined} onClick={onOpen}>{name}</button></h2>
      {children && <div id={id} hidden={!isOpen}>{isOpen && children}</div>}
    </li>
  );
}

/** A ready job: the few values that are yours, and the start. */
function Give({ mission: m, onOwn }: { mission: Mission; onOwn: (task: Partial<Task>) => void }) {
  const queries = useQueryClient(), go = useNavigate();
  const [typed, setTyped] = useState<Record<string, string>>({});
  const values = Object.fromEntries(m.asks_for.map((b) => [b.name, typed[b.name] ?? b.value]));
  const start = useMutation({
    mutationFn: () => api.mission(m.id, { values }),
    onSuccess: ({ id }) => { for (const key of ["runs", "missions"]) void queries.invalidateQueries({ queryKey: [key] }); void go(`/app/agents/${id}`, { viewTransition: true }); },
  });
  const wrong = start.error instanceof ApiError ? start.error.problems : [], lost = m.needs.find((x) => !x.there);
  const rest = wrong.filter((p) => !m.asks_for.some((b) => b.name === p.field));
  const send = (event: FormEvent) => { event.preventDefault(); if (!start.isPending) start.mutate(); };
  return (
    <form className={styles.give} data-short={(!lost && m.asks_for.length === 1 && m.asks_for[0]!.kind !== "words") || undefined} onSubmit={send} noValidate>
      {!lost && m.asks_for.length > 0 && (
        <div className={styles.boxes}>{m.asks_for.map((b) => <Value key={b.name} box={b} value={values[b.name]!} wrong={wrong.find((p) => p.field === b.name)?.problem} onChange={(v) => setTyped({ ...typed, [b.name]: v })} />)}</div>
      )}
      {(rest.length > 0 || (start.error && !wrong.length)) && <p className="fault" role="alert"><Icon name="alert" />{rest.map((p) => p.problem).join(". ") || start.error!.message}</p>}
      <div className={styles.start}>
        {lost ? <MainLink to={`/app/c/${lost.open}`}>{FIRST[lost.open] ?? `First: ${lost.what}`}</MainLink> : <Main type="submit" doing={start.isPending ? "works" : "rests"} works="Giving it away">Start</Main>}
        {m.last && <span className="quiet">{took(m.last.seconds * 1000)} last time</span>}
      </div>
      <details className="fold">
        <summary>What you get<Icon name="open" /></summary>
        <div className={styles.more}>
          <ul className="plain">{m.you_get.map((g) => <li key={g}>{g}</li>)}</ul>
          <p>{m.role.name} leads, with {m.effort} effort. It may read {m.reads.map((r) => r.what.charAt(0).toLowerCase() + r.what.slice(1)).join("; ")}.</p>
          <button type="button" className="button second" onClick={() => onOwn({ task: filled(m.task, values), agent: m.role.id, effort: m.effort, limits: m.limits.map((l) => filled(l, values)) })}>Change the whole job</button>
        </div>
      </details>
    </form>
  );
}

const INPUT: Partial<Record<NonNullable<Box["kind"]>, { type?: string; inputMode?: "numeric" | "decimal" }>> = {
  day: { type: "date" }, number: { inputMode: "decimal" }, percent: { inputMode: "decimal" }, days: { inputMode: "numeric" }, months: { inputMode: "numeric" },
};

function Value({ box, value, wrong, onChange }: { box: Box; value: string; wrong: string | undefined; onChange: (v: string) => void }) {
  const id = useId(), named = { id, className: "input", value, "aria-invalid": wrong ? true : undefined, "aria-describedby": wrong ? `${id}-wrong` : undefined } as const;
  return (
    <div className="field" data-wide={box.kind === "words" || undefined}>
      <label htmlFor={id}>{box.label}</label>
      {box.choices?.length
        ? <span className="select"><select {...named} onChange={(e) => onChange(e.target.value)}>{box.choices.map((c) => <option key={c}>{c}</option>)}</select><Icon name="open" /></span>
        : box.kind === "words"
          ? <textarea {...named} rows={3} maxLength={1000} onChange={(e) => onChange(e.target.value)} />
          : <input {...named} {...INPUT[box.kind ?? "name"]} autoComplete="off" onChange={(e) => onChange(e.target.value)} />}
      {wrong && <span className="fault" id={`${id}-wrong`}><Icon name="alert" />{wrong}</span>}
    </div>
  );
}

/** So many of your own jobs are looked at to find the one that shows most. */
const OWN_JOBS = 5;

/** An agent at work, and over it what it answered: once you chose a job, its last run; before that, and
 *  for a job that never ran, the one of yours that says most, or the example that comes with Finbuzz.
 *  It is always a real run, played again and marked as such. */
function Living({ wanted, ready, names }: { wanted: string | null; ready: string[]; names: ReadonlyMap<string, string> }) {
  const jobs = useQuery({ queryKey: ["runs", "jobs"], queryFn: ownJobs }), isRead = !!jobs.data || !!jobs.error;
  const own = jobs.data?.filter((r) => r.status === "done" && r.has_answer !== false).slice(0, OWN_JOBS).map((r) => r.id) ?? [];
  const best = useStrongest(isRead ? [...new Set([...ready, ...own])] : []), id = wanted ?? best;
  if (id) return <Played key={id} id={id} names={names} />;
  return !isRead || best === undefined ? <figure className={styles.living} /> : <Example />;
}

function Played({ id, names }: { id: string; names: ReadonlyMap<string, string> }) {
  const story = useQuery({ queryKey: ["story", id], queryFn: () => api.story(id), retry: false, refetchOnWindowFocus: false });
  const run = useQuery({ queryKey: ["run", id], queryFn: () => api.run(id), retry: false, refetchOnWindowFocus: false });
  if (story.error) return <Example />;
  // The answer takes its room before the picture does, so that nothing moves when it comes.
  if (!story.data || run.isPending) return <figure className={styles.living} />;
  const { title, mission } = story.data.run;
  return (
    <figure className={`${styles.living} arrive`} style={{ "--n": 3 }}>
      <figcaption className={styles.past}>
        <Asked says={names.get(mission ?? "") ?? askedOf(title)} />
        {run.data && hasAnswer(story.data) && <Verdict story={story.data} run={run.data} brief />}
        <Link to={`/app/agents/${id}`} viewTransition>Read the whole answer<Icon name="right" /></Link>
      </figcaption>
      <Run id={id} auto brief />
    </figure>
  );
}

function Example() {
  const story = useQuery({ queryKey: ["story", "example"], queryFn: async () => (await import("../run/samples/stories/repair.json")).default as unknown as Story, staleTime: Infinity });
  return (
    <figure className={`${styles.living} arrive`} style={{ "--n": 3 }}>
      {story.data && (
        <>
          <figcaption className={styles.past}>
            <Asked says={story.data.run.title} example />
            <p className={styles.verdict}>{EXAMPLE_SAYS}</p>
          </figcaption>
          <Large story={story.data} auto example brief />
        </>
      )}
    </figure>
  );
}
/** The answer of the recorded job, in a sentence. Its figures are those of the recording. */
export const EXAMPLE_SAYS = "You would pay ₹43,391.16 a month, and ₹54,13,879.44 of interest in all.";

const Asked = ({ says, example }: { says: string; example?: boolean }) => (
  <p className={styles.asked}><span className="quiet">{example ? "Example" : "Done for you"}</span><span className="yours">{says}</span></p>
);
