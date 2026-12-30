import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import { api } from "../api/client";
import type { Schedule } from "../api/types";
import { ChartView } from "../charts/ChartView";
import { answerOf } from "../lib/answer";
import { change, day, direction, figure, moment, money } from "../lib/figures";
import { Icon, type IconName } from "../lib/Icon";
import { Empty, Failed, Loading } from "../lib/States";
import { Relief } from "../tour/Relief";
import { useAsked, today } from "./asked";
import { coinOf, factOf, rowsOf, tablesOf, words } from "./cells";
import { shareAt } from "./Glance";
import { areOwn, halves, Limits, limitsOf, standing } from "./Limits";
import { LostPortfolios, marked, minus } from "./Panels";
import { Picker } from "./PortfolioParts";
import { ALL } from "./portfolios";
import type { Drawn, Place } from "./types";
import styles from "./workspaces.module.css";

const LONG_DAY: Intl.DateTimeFormatOptions = { weekday: "long", day: "numeric", month: "long", timeZone: "Asia/Kolkata" };
const TODAY = "Your portfolios today";
const MOST_BRIEF = 9, MOST_WAITING = 4;

export function DayHead({ place }: { place: Place }) {
  return <div className="head"><h1>{new Date().toLocaleDateString("en-GB", LONG_DAY).replace(/^(\w+),? /, "$1, ")}</h1><Picker place={place} /></div>;
}

/** The relief of the sectors. The guide has the page of a sector. */
export function SectorRelief() {
  const go = useNavigate();
  return <Relief onOpen={(symbol) => void go(`/app/research/sectors?sector=${encodeURIComponent(symbol)}`, { viewTransition: true })} />;
}

/** A brief of the morning or the evening as it was written by code, without the numbers of its sources. */
export function Brief({ answer }: Drawn) {
  const parts: [string, string[]][] = [];
  for (const { About, What } of rowsOf(answer, "The brief").slice(0, MOST_BRIEF)) {
    const says = minus(words(What).replace(/ \[\d+\]/g, ""));
    const last = parts.at(-1);
    if (last && last[0] === About) last[1].push(says);
    else parts.push([words(About), [says]]);
  }
  return (
    <div className="written">
      <p>{marked(minus(answer.headline), answer.status)}</p>
      {parts.map(([about, says]) => <p key={about}>{marked(says.join(" "), answer.status)}</p>)}
      <p className="by">Written by code from saved figures. No model was asked. The full answer names the source of each figure.</p>
    </div>
  );
}

/** What the person owns, the change of the day, and the limits, those that are broken first. */
export function Worth({ answer, place }: Drawn) {
  // One table for each currency, so a row takes the money of its own table.
  const rows = answer.tables.filter((t) => t.title === TODAY).flatMap((t, n) => tablesOf(answer, TODAY)[n]!.map((row) => ({ row, coin: coinOf(t.units[t.columns.indexOf("Value")] === "USD" ? "US" : "IN") })));
  const main = rows.find(({ row }) => row.Portfolio === place.portfolio) ?? rows[0];
  if (!main) return <p className="quiet">{answer.headline}</p>;
  const moved = main.row["Change since the close before"];
  const known = (shown: string) => (answer.status === "ok" ? shown : <span className={answer.status}>{shown}</span>);
  return (
    <div className="worth">
      <h3>{words(main.row.Portfolio)}</h3>
      <p className="figure"><span className={main.row.Value === null ? "unknown" : "n"}>{known(money(main.row.Value, main.coin))}</span></p>
      {moved !== null && <p className={`n ${["loss", "", "gain"][direction(moved) + 1]}`}>{known(change(moved, main.coin))} since the close before</p>}
      <OwnLimits portfolio={words(main.row.Portfolio)} />
      {rows.filter((r) => r !== main).map(({ row: r, coin }) => (
        <p className="row small" key={words(r.Portfolio)}>
          <b>{words(r.Portfolio)}</b> <span className={r.Value === null ? "unknown" : "n"}>{money(r.Value, coin)}</span>
          {Number(r["Limits broken"]) > 0 && <span className="chip loss"><Icon name="alert" />{figure(r["Limits broken"])} broken</span>}
        </p>
      ))}
    </div>
  );
}

function OwnLimits({ portfolio }: { portfolio: string }) {
  const { run } = useAsked({ capability: "portfolio.health", given: { portfolio } });
  const answer = run && answerOf(run), limits = limitsOf(answer), own = areOwn(answer);
  if (!limits.length) return null;
  return (
    <>
      {!own && <p className="small quiet">You have set no limits. These are marks that many people use.</p>}
      <Limits limits={limits.slice(0, 3)} own={own} />
    </>
  );
}

interface Seen { icon: IconName; tone: string; says: string; more: string; when: string; to: string }

/** What wants a look: limits, then stops, targets and reviews of the journal, then weak shares. */
export function LookAt({ place }: { place: Place }) {
  const given = place.portfolio ? { portfolio: place.portfolio } : null;
  const asked = [
    useAsked(given && { capability: "portfolio.health", given }),
    useAsked(given && { capability: "portfolio.ideas", given }),
    useAsked(given && { capability: "portfolio.momentum", given }),
  ] as const;
  const [health, ideas, momentum] = asked.map(({ run }) => (run ? answerOf(run) : null));
  const at = (answer: typeof health) => (answer?.as_of ? day(answer.as_of) : "");
  const own = areOwn(health), coin = coinOf(ideas?.market);
  const seen: Seen[] = limitsOf(health).filter((l) => l.status === "broken").map((l) => {
    const [name, rule] = halves(l);
    return { icon: "alert", tone: own ? "loss" : "doubt", says: `${name}: ${own ? "your limit is broken" : "outside the usual mark"}`, more: `${standing(l)}. ${own ? "Your limit" : "The usual mark"} is ${rule}`, when: at(health), to: "/app/portfolio" };
  });
  for (const r of rowsOf(ideas, "Ideas and holdings")) {
    const state = words(r.State), passed = state.includes("the stop is passed"), reached = state.includes("the target is reached");
    if (state === "nothing to do" || state === "held without a written idea") continue;
    const more = [
      r.Price !== null && `Price ${money(r.Price, coin)}`, passed && `your stop ${money(r.Stop, coin)}`, reached && `your target ${money(r.Target, coin)}`,
      state.includes("a review is due") && `you wanted to look again on ${day(words(r["Look again on"]))}`,
    ].filter(Boolean).join(", ");
    seen.push({ icon: passed ? "down" : reached ? "up" : "clock", tone: "mine", says: `${words(r.Symbol)}: ${state}`, more, when: at(ideas), to: shareAt(words(r.Symbol), ideas?.market) });
  }
  if (Number(factOf(momentum, "Weak holdings")?.value) > 0) seen.push({ icon: "down", tone: "", says: momentum!.headline, more: "Under their 200-day average and behind the index", when: at(momentum), to: "/app/portfolio" });

  const waits = place.reading || asked.some((a) => a.state === "working" || a.state === "reading");
  const lost = asked.some((a) => a.state === "failed" || (a.run && !answerOf(a.run)));
  const unsure = [health, ideas, momentum].some((a) => a && a.status !== "ok") || limitsOf(health).some((l) => l.status === "not verified");
  return (
    <section aria-label="To look at" className={styles.panel}>
      <h2>To look at</h2>
      {place.lost ? <LostPortfolios why={place.lost} />
        : !place.portfolio && !place.reading
        ? <Empty title="No holdings are saved yet."><p>With one, broken limits and passed stops stand here. <Link to="/app/c/portfolio.save" viewTransition>Save a portfolio</Link></p></Empty>
        : <>
            {seen.length > 0 && (
              <ul className="lines">
                {seen.map((s) => (
                  <li key={s.says}>
                    <Link className="line" to={s.to} viewTransition>
                      <Icon name={s.icon} className={s.tone} />
                      <span><strong>{s.says}</strong>{s.more && <><br /><span className="quiet">{s.more}</span></>}</span>
                      <span className="when">{s.when}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
            {waits ? <Loading what="Comparing with your limits and your journal" />
              : lost ? <p className="why">Not everything could be compared. The portfolio page says what is missing.</p>
              : unsure ? <p className="why">Some figures are missing or old, so more may be broken than stands here. <Link to="/app/portfolio" viewTransition>See the portfolio</Link></p>
              : !seen.length && <p className="quiet">Nothing. No limit is broken, and no stop or target of your journal is reached.</p>}
          </>}
    </section>
  );
}

export const AboutLookAt = () => (
  <>
    <p><b>To look at</b></p>
    <p>A rule of <span className="yours">yours</span> or a fact about what you hold. Never advice to buy or sell.</p>
  </>
);

/** What waits for a yes. The page of approvals shows every value before the person decides. */
export function Waiting() {
  const { data, error, refetch } = useQuery({ queryKey: ["approvals"], queryFn: api.approvals });
  return (
    <section aria-label="Waits for your yes" className={styles.panel}>
      <div className={`head ${styles.name}`}><h2>Waits for your yes</h2>{data && data.length > MOST_WAITING && <Link className="small" to="/app/approvals" viewTransition>All {figure(data.length)}</Link>}</div>
      {error ? <Failed error={error} again={() => void refetch()} />
        : !data ? <Loading what="Reading what waits" />
        : !data.length ? <p className="quiet">Nothing waits. When a service wants to change something, it asks here first.</p>
        : (
          <ul className="lines">
            {data.slice(0, MOST_WAITING).map((a) => (
              <li key={a.id}>
                <Link className="line" to="/app/approvals" viewTransition>
                  <Icon name="approve" className="mine" />
                  <span><strong>{a.says}</strong><br /><span className="quiet">Look at every value, then say yes or no</span></span>
                  <span className="when">ends {moment(a.expires_at)}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
    </section>
  );
}

export const AboutWaiting = () => <p>A question ends by itself after two days. Then nothing is done.</p>;

/** The last day of each job, and when it runs next. */
export function RanByItself() {
  const { data, error, refetch } = useQuery({ queryKey: ["schedules"], queryFn: api.schedules });
  const jobs = data?.filter((s) => s.is_on || s.days.length > 0) ?? [];
  return (
    <section aria-label="Ran by itself" className={styles.panel}>
      <div className={`head ${styles.name}`}><h2>Ran by itself</h2><Link className="small" to="/app/harness/runs" viewTransition>All runs</Link></div>
      {error ? <Failed error={error} again={() => void refetch()} />
        : !data ? <Loading what="Reading the schedules" />
        : !jobs.length ? <Empty title="Nothing runs by itself yet."><p>Finbuzz can write the brief before the market opens and the review after it closes. <Link to="/app/settings/schedules" viewTransition>Choose what runs</Link></p></Empty>
        : (
          <div className="t-wrap" tabIndex={0} role="region" aria-label="What ran by itself">
            <table className="t" aria-label="What ran by itself">
              <thead><tr><th scope="col">What</th><th scope="col">Last time</th><th scope="col">State</th><th scope="col">Next</th></tr></thead>
              <tbody>{jobs.map((j) => <Job key={j.name} job={j} />)}</tbody>
            </table>
          </div>
        )}
    </section>
  );
}

const DAY_STATES: Record<string, [string, IconName, string]> = {
  "no answer": ["doubt", "broken", "No answer"], ran: ["", "check", "Ran"],
  missed: ["loss", "alert", "Missed"], failed: ["loss", "alert", "Failed"], cancelled: ["", "stop", "Stopped"], done: ["gain", "check", "Done"],
};

function Job({ job }: { job: Schedule }) {
  const last = [...job.days].sort((a, b) => (a.day < b.day ? 1 : -1))[0];
  // A job that ended without an answer is "done" for the schedule. Only the list of runs knows it.
  const { data: runs } = useQuery({ queryKey: ["runs"], queryFn: api.runs });
  const run = runs?.find((r) => r.id === last?.run_id);
  const ended = last?.run_status === "done" ? (!run ? "ran" : run.has_answer ? "done" : "no answer") : last?.run_status ?? "";
  const [tone, icon, word] = (last && DAY_STATES[last.status === "missed" ? "missed" : ended]) ?? ["", "clock", "Working"];
  return (
    <tr>
      <th scope="row">{last?.run_id ? <Link to={`/app/c/${job.capability}?result=${last.run_id}`} viewTransition>{job.title}</Link> : job.title}</th>
      <td className={styles.day}>{last ? day(last.day) : <span className="quiet">not yet</span>}</td>
      <td>{last && <span className={`chip ${tone}`}><Icon name={icon} />{word}{last.is_late && ", late"}</span>}</td>
      <td className={styles.day}>{job.is_on ? `at ${job.at.slice(0, 5)}` : <span className="quiet">switched off</span>}{job.is_on && last?.day !== today() && <span className="sr"> on the next trading day</span>}</td>
    </tr>
  );
}

export const AboutRan = () => <p>Jobs only calculate. They never ask a model, change your records or send an order.</p>;

/** The moves of the shares in this portfolio, as the report gave them. */
export function Moves({ answer, place }: Drawn) {
  const all = rowsOf(answer, "Largest moves"), rows = place.portfolio === ALL ? all : all.filter((r) => r.Portfolio === place.portfolio);
  if (!all.length) return <p className="quiet">No holding has two closing prices to compare.</p>;
  if (!rows.length) return <p className="quiet">None of them is in {place.portfolio}. The full answer has those of your other portfolios.</p>;
  return (
    <>
      <p className="small quiet">From the close before to that of {day(words(rows[0]!.Day))}</p>
      <ChartView
        known={answer.status} level="h3"
        chart={{ title: "Move of each holding", kind: "bar", x: rows.map((r) => r.Symbol ?? null), series: { Move: rows.map((r) => r.Move ?? null) }, unit: "%", marks: [] }}
      />
    </>
  );
}
