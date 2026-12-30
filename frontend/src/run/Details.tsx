import type { ReactNode } from "react";
import { Written } from "../capability/Written";
import { day, moment, number, time } from "../lib/figures";
import { Icon, type IconName } from "../lib/Icon";
import { modelName } from "../lib/models";
import type { AnswerRef, Check, Story, Turn } from "./harness";
import { agentOf, nameOf, rootOf, STAGES, type Place, type StageName } from "./scene";
import { useFigures } from "./Pour";
import { took } from "./story";
import styles from "./details.module.css";

/** Everything that was saved about one stage. It lies behind a press on the stage. */
export function Details({ story, stage, place, figure, says, onAll }: { story: Story; /** The answer in words. "" when it is not here. */ says: string; stage: StageName; place: Place | null; figure: (r: AnswerRef) => string | null; onAll: () => void }) {
  return (
    <div className={`slab ${styles.details}`}>
      <h3>{place ? place.name : STAGES[stage]}</h3>
      {story.held_back && <p>{story.held_back}</p>}
      {stage === "context" ? <Context story={story} /> : stage === "plan" ? <Plan story={story} />
        : stage === "work" ? <Work story={story} place={place} onAll={onAll} /> : stage === "checks" ? <Checks story={story} />
          : stage === "yours" ? <Yours story={story} /> : <Answer story={story} figure={figure} says={says} />}
    </div>
  );
}

const Part = ({ name, children }: { name: string; children: ReactNode }) => <section><h4>{name}</h4>{children}</section>;
const List = ({ of }: { of: ReactNode[] }) => <ul className={styles.list}>{of.map((one, n) => <li key={n}>{one}</li>)}</ul>;

function Context({ story: { context: c, not_recorded } }: { story: Story }) {
  const last = c.window?.at(-1), all = c.parts?.reduce((sum, p) => sum + p.about_tokens, 0) ?? 0;
  // The same reason once, with everything it kept back.
  const why = new Map<string, string[]>();
  for (const l of c.left_out) why.set(l.why, [...(why.get(l.why) ?? []), l.what]);
  return (
    <>
      <p className={styles.says}>{c.says}</p>
      <div className={styles.parts}>
        {!!c.entered.length && <Part name="What you entered"><dl>{c.entered.map((e) => <div key={e.label}><dt>{e.label}</dt><dd className="yours">{e.lines.join(", ")}</dd></div>)}</dl></Part>}
        {!!c.notes?.length && <Part name="Your notes"><List of={c.notes.map((n) => <span className="yours">{n.text}</span>)} /></Part>}
        {!!c.limits?.length && <Part name="Your limits"><List of={c.limits.map((l) => <span className="yours">{l}</span>)} /></Part>}
        {!!c.files?.length && <Part name="Your files"><List of={c.files.map((f) => <><span className="yours">{f.name ?? "A file you deleted"}</span> {SAW[f.model_saw]}</>)} /></Part>}
        {c.holdings && <Part name="What you own"><p>{c.holdings.says}</p></Part>}
        {last && (
          <Part name="The model’s window">
            <p>{number(last.used, "tokens")} in the last call{last.of ? `, of at most ${number(last.of)}` : ""}</p>
            {!!c.parts?.length && <ul className={styles.bars}>{c.parts.map((p) => <li key={p.what} style={{ "--k": p.about_tokens / all }}><span>{p.what}</span><span>about {number(p.about_tokens)}</span></li>)}</ul>}
          </Part>
        )}
        {!!c.offered?.length && <Part name="Offered to it"><List of={c.offered.map((o) => <>{o.title}{o.why && <small>{o.why}</small>}</>)} /></Part>}
        {why.size > 0 && <Part name="Left out"><List of={[...why].map(([because, what]) => <>{what.slice(0, 3).join(", ")}{what.length > 3 && ` and ${what.length - 3} more`}<small>{because}</small></>)} /></Part>}
        {c.pages.length > 0 && <Part name="Put on one page"><List of={c.pages.map((p) => p.says)} /></Part>}
        {not_recorded.length > 0 && <Part name="Not recorded"><List of={not_recorded} /></Part>}
      </div>
    </>
  );
}
const SAW = { figures: "went to the model", places: "stayed here; the model saw where each figure stands", nothing: "stayed here" };

const SIGN: Record<Turn["state"], { icon: IconName; look: string; says: string }> = {
  done: { icon: "check", look: "", says: "Done" }, now: { icon: "clock", look: "", says: "At work" }, next: { icon: "todo", look: "", says: "Next" },
  failed: { icon: "cross", look: "loss", says: "Failed" }, refused: { icon: "stop", look: "loss", says: "Refused" }, skipped: { icon: "broken", look: "", says: "Left out" },
};
const Sign = ({ state }: { state: Turn["state"] }) => <Icon name={SIGN[state].icon} className={SIGN[state].look} label={SIGN[state].says} />;

function Plan({ story }: { story: Story }) {
  if (!story.plan.length) return <p className={styles.says}>{story.run.role ? "There was no plan: the agent chose each step when it saw what the last one brought." : "One service did it, so no plan was needed."}</p>;
  return <ul className={styles.turns}>{story.plan.map((p) => <li key={p.id} className={styles.row}><Sign state={p.state} /><span><b>{p.part}</b><small>{p.who?.name ?? "Code"}</small></span>{p.asks_you && <span className="yours">asks you</span>}</li>)}</ul>;
}

function Work({ story, place, onAll }: { story: Story; place: Place | null; onAll: () => void }) {
  const root = rootOf(story), all = story.work.filter((t) => t !== root || story.work.length === 1);
  const helper = place?.kind === "agent" ? all.find((t) => t.kind === "helper" && agentOf(story, t).id === place.id) : undefined;
  const shown = !place ? all : helper ? all.filter((t) => t === helper || t.parent === helper.id) : all.filter((t) => isAt(t, place));
  return (
    <>
      <ul className={styles.turns}>{shown.map((t) => <One key={t.id} turn={t} inside={!place && !!t.parent && t.parent !== root?.id} />)}</ul>
      {shown.length === 0 && <p>No step of its own was saved.</p>}
      {place && shown.length < all.length && <button type="button" className="button second" onClick={onAll}>All {all.length} steps</button>}
    </>
  );
}
function isAt(t: Turn, p: Place): boolean {
  if (p.kind === "source") return t.sources.some((s) => s.name === p.name);
  if (p.kind === "service") return p.id === `service:${t.uses ?? t.title}` && t.kind === "service";
  return { agent: "helper", finder: "search", sum: "sum", program: "program", yours: "source" }[p.kind] === t.kind || (p.kind === "finder" && t.id === "memory");
}

const PAID = { free: "free", plan: "on your plan", paid: "paid" };
function One({ turn: t, inside }: { turn: Turn; inside: boolean }) {
  const about = [t.agent?.name, t.model && modelName(t.model), t.tokens && `${number(t.tokens.read)} tokens read, ${number(t.tokens.written)} written`, t.paid_by && PAID[t.paid_by]].filter(Boolean).join(", ");
  return (
    <li className={inside ? styles.inside : undefined}>
      <details>
        <summary className={styles.row}><Sign state={t.state} /><span>{t.why ? <b>“{t.why}”</b> : <b>{t.title}</b>}{t.came && <small>{t.came}</small>}</span><span className={styles.took}>{t.ms !== null ? took(t.ms) : ""}</span></summary>
        <dl>
          {t.why && <div><dt>What it did</dt><dd>{t.title}. The words above are its own.</dd></div>}
          {t.asked && <div><dt>Asked</dt><dd>{t.asked}</dd></div>}
          {t.found_by && <div><dt>Why this one</dt><dd>{t.found_by}</dd></div>}
          {t.sources.length > 0 && <div><dt>From</dt><dd>{t.sources.map((s) => <span key={`${s.name}${s.what}`} className={styles.from}><b>{s.name}</b>: {s.what}, fetched {day(s.fetched_at)}{!s.model_may_read && ". No hosted model may read it"}</span>)}</dd></div>}
          {t.day && <div><dt>Figures of</dt><dd>{day(t.day)}</dd></div>}
          {t.model_saw && <div><dt>The model saw</dt><dd>{{ figures: "the figures", places: "where each figure stands, not the figure", nothing: "nothing of it" }[t.model_saw]}</dd></div>}
          {about && <div><dt>Who</dt><dd>{about}</dd></div>}
          {t.at && <div><dt>Saved</dt><dd>{time(t.at)}</dd></div>}
        </dl>
      </details>
    </li>
  );
}

const RESULT: Record<Check["result"], { icon: IconName; look: string; says: string }> = { passed: { icon: "check", look: "gain", says: "Passed" }, found: { icon: "alert", look: "doubt", says: "Found something" }, not_checked: { icon: "broken", look: "", says: "Could not be checked" } };
function Checks({ story: { checks: c } }: { story: Story }) {
  return (
    <>
      <p className={styles.says}>{c.says}</p>
      <ul className={styles.turns}>
        {c.checks.map((x, n) => <li key={n} className={styles.row}><Icon name={RESULT[x.result].icon} className={RESULT[x.result].look} label={RESULT[x.result].says} /><span><b>{x.name}</b><small>{x.says}</small></span></li>)}
        {c.exams.map((x) => <li key={`${x.model}${x.work}`} className={styles.row}><Icon name={x.state === "passed" ? "check" : "alert"} className={x.state === "passed" ? "gain" : "doubt"} /><span><b>Exam of the model</b><small>{x.says}</small></span></li>)}
      </ul>
    </>
  );
}

const SAID = { waiting: "Waits for you", yes: "You said yes", no: "You said no", "too old": "Nobody answered in time, so it was not done" };
const Yours = ({ story: { yours } }: { story: Story }) => (yours.length === 0
  ? <p className={styles.says}>Nothing was changed, so there was nothing to ask you.</p>
  : <ul className={styles.turns}>{yours.map((y) => <li key={y.id} className={styles.row}><Icon name="approve" /><span><b>{y.says}</b><small><span className="yours">{SAID[y.state]}</span>{y.decided_at && `, ${moment(y.decided_at)}`}</small></span></li>)}</ul>);

const FROM: Record<AnswerRef["proof"], string> = { service: "A service", sum: "A sum", read: "Read by the agent", you: "You said it", none: "No proof" };
function Answer({ story, figure, says }: { story: Story; figure: (r: AnswerRef) => string | null; says: string }) {
  const known = new Map(story.work.map((t) => [t.id, t])), figures = useFigures(story, Infinity);
  return (
    <>
      {says && <Written text={says} />}
      {story.made_by && <p className="quiet">{story.made_by.says}</p>}
      {figures.length > 0 && (
        <details className="fold">
          <summary>{number(figures.length, figures.length === 1 ? "figure" : "figures")}, and where each comes from<Icon name="open" /></summary>
          <div className="t-wrap" tabIndex={0} role="region" aria-label="Every figure of the answer">
            <table className="t"><thead><tr><th scope="col" className="n">Figure</th><th scope="col">What it is</th><th scope="col">Where it comes from</th></tr></thead>
              <tbody>{figures.map((r) => (
                <tr key={`${r.where}${r.start}`}>
                  <td className="n">{figure(r) ?? <span className="kept">kept</span>}</td><td>{nameOf(r.label)}{r.how && <small className={styles.how}>{r.how}</small>}</td>
                  <td>{r.proof === "you" ? <span className="yours">{FROM.you}</span> : r.turns[0] ? known.get(r.turns[0])?.title ?? FROM[r.proof] : FROM[r.proof]}</td>
                </tr>
              ))}</tbody></table>
          </div>
        </details>
      )}
      {!figures.length && !says && !story.made_by && <p>There is no answer yet.</p>}
    </>
  );
}
