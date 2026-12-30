import { useQuery } from "@tanstack/react-query";
import { useState, type CSSProperties, type ReactNode } from "react";
import { Link, useParams } from "react-router";
import { api } from "../api/client";
import type { Models, Schedule, Value } from "../api/types";
import { answerOf, isOpen } from "../lib/answer";
import { moment } from "../lib/figures";
import { Icon, type IconName } from "../lib/Icon";
import { Failed, Loading } from "../lib/States";
import { Behind } from "../page/Feature";
import { Page } from "../page/Page";
import { Lost } from "../shell/Broken";
import { useAsked } from "../workspaces/asked";
import { rowsOf, words } from "../workspaces/cells";
import { NoAnswer, Panels, sentence } from "../workspaces/Panels";
import { ARCHIVE, COPIES, DRIFT, WARNINGS } from "../workspaces/settings";
import { Schedules, Sources } from "../workspaces/SettingsParts";
import type { Held, Place } from "../workspaces/types";
import { Core } from "../metal/Core";
import { Gate } from "./Gate";
import { areOff, leftOf } from "./models";
import styles from "./places.module.css";
import { StopPage } from "./StopPage";
import { Vessel } from "./Vessel";

const HERE = { key: "", url: new URLSearchParams(), portfolio: "" } as unknown as Place;
const panel = (held: Held) => () => <Panels panels={[held]} place={HERE} plain />;

/** /app/settings, and by the names of the address its pages. */
export function SettingsPage() {
  const { page = "" } = useParams();
  const One = ({ "": AllSettings, sources: SourcesPage, schedules: SchedulesPage, stop: StopPage, health: HealthPage, vault: KeysPage } as Record<string, () => ReactNode>)[page];
  return One ? <One key={page} /> : <Lost />;
}

const useSwitch = () => useQuery({ queryKey: ["shell"], queryFn: api.shell });
const useSchedules = () => useQuery({ queryKey: ["schedules"], queryFn: api.schedules });
const useModels = () => useQuery({ queryKey: ["models"], queryFn: api.models });
const byItself = (all: Schedule[]) => { const on = all.filter((s) => s.is_on).length; return on ? `${on} of ${all.length} jobs run by themselves` : "Nothing runs by itself"; };
const READS = "Looking how it is";
const ORDERS: Record<string, string> = { open: "Orders are allowed", stopped: "All orders are stopped", "never set": "Orders are stopped" };

/** The board: what matters most is the largest, and each part shows how it stands now. */
function AllSettings() {
  const about = useSwitch(), jobs = useSchedules(), models = useModels();
  const orders = about.data && (ORDERS[about.data.stop] ?? ORDERS["never set"]!), alive = models.data?.worker_alive;
  return (
    <Page question="How is Finbuzz set up?" title="Settings" close says={orders && jobs.data && `${orders}. ${byItself(jobs.data)}.`}>
      <ul className={styles.board}>
        <Part n={0} to="/app/settings/stop" name="Stop switch" now={orders ?? (about.error ? "Not known now" : READS)} large>{orders && <Gate high={236} open={about.data!.stop === "open"} />}</Part>
        <Part n={1} to="/app/settings/schedules" name="Schedules" now={jobs.data ? byItself(jobs.data) : jobs.error ? "Not known now" : READS}><Hours of={jobs.data ?? []} small /></Part>
        <Part n={2} to="/app/harness/models" name="Models" now={models.data ? areOff(models.data.limits) ? "None can be asked just now" : `${models.data.limits.length} of them do the thinking` : models.error ? "Not known now" : READS}>
          <span className={styles.glasses}>{models.data?.limits.map((m) => <Vessel key={`${m.provider} ${m.model}`} part={leftOf(m).part} r={24} />)}</span>
        </Part>
        <Part n={3} to="/app/settings/health" name="Health" now={alive === undefined ? (models.error ? "Not known now" : READS) : alive ? areOff(models.data!.limits) ? "Works, but no AI model can be asked" : "The worker runs" : "The worker does not run"} wrong={alive === false}>
          {alive !== undefined && <Core size={92} state={alive ? "rests" : "refused"} />}
        </Part>
        <Part n={4} to="/app/settings/sources" name="Sources" now="Where every figure comes from" icon="table" />
        <Part n={5} to="/app/settings/vault" name="Keys" now="In one file on this Mac" icon="kept" />
        <Part n={6} to="/app/first" name="Show me round" now="Four steps on the real pages" icon="guide" />
      </ul>
    </Page>
  );
}

function Part({ n, to, name, now, wrong, large, icon, children }: { n: number; to: string; name: string; now: string; wrong?: boolean; large?: boolean; icon?: IconName; children?: ReactNode }) {
  return (
    <li className="arrive" style={{ "--n": 5 + n }} data-large={large || undefined} data-plain={icon ? "" : undefined}>
      <Link className="slab" to={to} viewTransition>
        {icon ? <i><Icon name={icon} /></i> : <span className={styles.shows} aria-hidden="true">{children}</span>}
        <span className={styles.stands}><b>{name}</b><small data-wrong={wrong ? "" : undefined}>{now}</small></span>
        <Icon name="right" />
      </Link>
    </li>
  );
}

// ---------- What runs by itself ----------

const FIRST = 8, LAST = 22, OPENS = 9.25, CLOSES = 15.5;
const hourOf = (at: string) => { const [h = 0, m = 0] = at.split(":").map(Number); return h + m / 60; };
const along = (hour: number) => `${((Math.min(LAST, Math.max(FIRST, hour)) - FIRST) / (LAST - FIRST)) * 100}%`;

function SchedulesPage() {
  const { data } = useSchedules(), on = data?.filter((s) => s.is_on).length ?? 0;
  const all = [...(data ?? [])].sort((a, b) => (a.at < b.at ? -1 : 1));
  return (
    <Page question="What runs by itself?" title="Schedules" close says={data && (on ? `${on} of ${data.length} jobs, once on each trading day.` : "Nothing yet. Switch on what you want to find ready.")}>
      <Hours of={all} />
      <Schedules />
      <Behind parts={[{ name: "What these jobs may do", show: () => <p>They only calculate. They never ask a model, change your records or send an order. When this Mac slept, the newest missed job runs once and says that it is late.</p> }]} />
    </Page>
  );
}

/** The day as one line: a bead for each job, amber when it is switched on. */
function Hours({ of, small }: { of: Schedule[]; small?: boolean }) {
  return (
    <div className={`${styles.hours} ${small ? "" : "arrive"}`} style={{ "--n": 5 }} data-small={small || undefined} aria-hidden="true">
      <span className={styles.market} style={{ left: along(OPENS), right: `calc(100% - ${along(CLOSES)})` }}><small>The market is open</small></span>
      {of.map((s, n) => <span key={s.name} className={styles.hour} data-on={s.is_on ? "" : undefined} data-up={n % 2 ? "" : undefined} style={{ left: along(hourOf(s.at)) }}><i />{!small && <span><b>{s.title}</b><small>{s.at.slice(0, 5)}</small></span>}</span>)}
    </div>
  );
}

// ---------- Where figures come from ----------

/** The states of a source, in the order in which one wants to know them. */
const STATES: [string, (state: string) => boolean][] = [["Work now", (s) => s === "works"], ["Your own files", (s) => s === "your files"], ["Not asked yet", (s) => s === "not asked"], ["Rest for a while", (s) => s === "resting"], ["Switched off", (s) => s === "off"]];
type Row = Record<string, Value | undefined>;

/** "16 of 35 work" sounds as if 19 were broken. Most of the others were never asked, or have no key. */
export function howMany(states: string[]): string {
  const of = (state: string) => states.filter((s) => s === state).length, n = { works: of("works"), new: of("not asked"), off: of("off"), rests: of("resting") };
  return `${n.works} work now${n.rests ? `, ${n.rests} rest after a problem` : ""}. ${[n.new && `${n.new} not needed yet`, n.off && `${n.off} switched off`].filter(Boolean).join(", ")}${n.new || n.off ? "." : ""}`.trim();
}

function SourcesPage() {
  const asked = useAsked({ capability: "data.sources", given: {}, refresh: 600 }), answer = asked.run && answerOf(asked.run);
  const rows = rowsOf(answer, "Sources") as Row[];
  const [chosen, choose] = useState("");
  const groups = STATES.map(([name, has]) => ({ name, rows: rows.filter((r) => has(words(r.State))) }));
  const rest = rows.filter((r) => !STATES.some(([, has]) => has(words(r.State))));
  const one = rows.find((r) => words(r.Source) === chosen) ?? rows[0];
  return (
    <Page question="Where do the figures come from?" title="Sources" close says={answer && howMany(rows.map((r) => words(r.State)))}>
      {asked.error ? <Failed error={asked.error} again={asked.again} />
        : !asked.run ? <Loading what="Asking every source how it is" />
        : !answer ? <NoAnswer run={asked.run} />
        : (
          <div className={styles.whence}>
            {one && <Source of={one} />}
            <div className={`${styles.names} arrive`} style={{ "--n": 6 }}>
              {[...groups, { name: "Something else", rows: rest }].filter((g) => g.rows.length).map((g) => (
                <div key={g.name}>
                  <h2>{g.name}</h2>
                  <ul className={styles.cloud}>{g.rows.map((r) => { const name = words(r.Source); return <li key={name}><button type="button" aria-pressed={r === one} onClick={() => choose(name)}>{name}</button></li>; })}</ul>
                </div>
              ))}
            </div>
          </div>
        )}
      <Behind parts={[
        ...(answer ? [{ name: "Every source as a table", show: () => <Sources answer={answer} /> }] : []),
        { name: "Switch a source on or off", show: () => <p>What the terms of a source do not clearly allow is off. <a href="/sources">Turn it on, or let a model read it</a>: that is your own decision and risk.</p> },
        { name: "What a provider learns", show: () => <p>Your internet address and the share you asked about. Not your name, and not how much you own.</p> },
      ]} />
    </Page>
  );
}

function Source({ of: r }: { of: Row }) {
  const terms = words(r.Terms), why = words(r.Why);
  return (
    <section className={`slab arrive ${styles.source}`} style={{ "--n": 5 }} aria-live="polite">
      <h3>{words(r.Source)}</h3>
      <p>{sentence(words(r.Gives))}{why && ` ${sentence(why)}`}</p>
      <p>{r["Last answer"] ? `Last answer ${moment(words(r["Last answer"]))}. ` : "It has not answered yet. "}{r["AI models may read it"] === true ? "Models may read it. " : "No model may read it. "}{terms.startsWith("https://") && <a href={terms} target="_blank" rel="noreferrer noopener">Its terms</a>}</p>
    </section>
  );
}

// ---------- Health and keys ----------

/** What works now, and what does not. A page that says only "Yes" is no use when prices are not renewed. */
export function runsOf(models: Pick<Models, "worker_alive" | "limits">, notes: string[]): string {
  if (!models.worker_alive) return "No. The background worker stands still: start Finbuzz again.";
  const not = [notes.some((n) => /fetch program is not running/i.test(n)) && "new prices are not fetched", areOff(models.limits) && "no AI model can be asked"].filter(Boolean);
  return not.length ? `Not all of it. Services work, but ${not.join(", and ")}.` : "Yes. Services, prices, models and schedules all work.";
}

function HealthPage() {
  const { data, error, refetch } = useModels();
  const kept = useAsked({ capability: "data.archive", given: {}, refresh: 600 }), answer = kept.run && answerOf(kept.run);
  return (
    <Page question="Does everything run?" title="Health" close says={data && (answer || !kept.run || !isOpen(kept.run)) && runsOf(data, answer?.notes ?? [])}>
      {error && <Failed error={error} again={() => void refetch()} />}
      {kept.error ? <Failed error={kept.error} again={kept.again} /> : !kept.run ? <Loading what="Looking at what is kept" /> : answer && <Back rows={rowsOf(answer, "Held") as Row[]} />}
      <Behind parts={[
        { name: "All that is kept, and what is missing", show: panel(ARCHIVE) },
        { name: "Warnings of Finbuzz", show: panel(WARNINGS) },
        { name: "Copies of what I saved", show: panel(COPIES) },
        { name: "Does anything behave differently?", show: panel(DRIFT) },
      ]} />
    </Page>
  );
}

const MOST_BARS = 12, STEP = 5;

/** How far back the kept figures go: one bar for each kind, on one line of years. */
function Back({ rows }: { rows: Row[] }) {
  const all = rows.map((r) => ({ name: `${words(r.Data)}, ${words(r.Source)}`, from: yearOf(r["First day"]), to: yearOf(r["Last day"]) })).filter((r) => r.from && r.to).sort((a, b) => a.from - b.from);
  if (!all.length) return null;
  const first = Math.floor(Math.min(...all.map((r) => r.from)) / STEP) * STEP, last = Math.ceil(Math.max(...all.map((r) => r.to))), part = (y: number) => ((y - first) / (last - first)) * 100;
  const years = Array.from({ length: Math.floor((last - first) / STEP) + 1 }, (_, n) => first + n * STEP);
  return (
    <figure className={`${styles.back} arrive`} style={{ "--n": 5, "--steps": (last - first) / STEP } as CSSProperties} aria-label="How far back the kept figures go">
      <div><span><small>How far back the figures go</small></span><div className={styles.years} aria-hidden="true">{years.map((y) => <b key={y} style={{ left: `${part(y)}%` }}>{y}</b>)}</div></div>
      {all.slice(0, MOST_BARS).map((r, n) => (
        <div key={`${r.name} ${n}`}><span>{r.name}<span className="sr">, from {Math.floor(r.from)} to {Math.floor(r.to)}</span></span><i style={{ "--from": `${part(r.from)}%`, "--to": `${100 - part(r.to)}%` } as CSSProperties} /></div>
      ))}
    </figure>
  );
}
const yearOf = (day: Value | undefined) => { const at = Date.parse(words(day)); return Number.isNaN(at) ? 0 : 1970 + at / (365.2425 * 86_400_000); };

function KeysPage() {
  return (
    <Page question="Where are my keys?" title="Keys" close says="In one file on this Mac. Finbuzz never shows them.">
      <ol className={styles.keys}>
        <li><i><Icon name="files" /></i><p><b>The file</b><span><code>.env</code>, in the folder of Finbuzz. You write a key into it with a text editor.</span></p></li>
        <li><i><Icon name="kept" /></i><p><b>Who reads it</b><span>Finbuzz, when it starts. No agent and no model sees it.</span></p></li>
        <li><i><Icon name="cross" /></i><p><b>To take a key away</b><span>Delete its line, and start Finbuzz again.</span></p></li>
      </ol>
    </Page>
  );
}
