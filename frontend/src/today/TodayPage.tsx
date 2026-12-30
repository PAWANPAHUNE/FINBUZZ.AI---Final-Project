import { useQuery } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { Link } from "react-router";
import { api } from "../api/client";
import type { Answer, Run } from "../api/types";
import { FirstPage } from "../first/FirstPage";
import { useVisit } from "../first/visit";
import { KEYS } from "../guide/features";
import { answerOf, isOpen } from "../lib/answer";
import { change, day, direction, money, percent } from "../lib/figures";
import { Icon } from "../lib/Icon";
import { Failed } from "../lib/States";
import { Core } from "../metal/Core";
import { MainLink } from "../metal/Main";
import { useMood } from "../metal/Room";
import { Behind } from "../page/Feature";
import { Focus } from "../page/Page";
import { jobOf } from "../page/FeaturePage";
import { useApprovals } from "../run/approvals";
import { Silver, type Job } from "../run/Silver";
import { useTitle } from "../shell/Sheet";
import { today, useAsked, type Asked } from "../workspaces/asked";
import { coinOf, rowsOf, words } from "../workspaces/cells";
import { day as whole } from "../workspaces/day";
import { Panels } from "../workspaces/Panels";
import { Picker } from "../workspaces/PortfolioParts";
import { ALL, usePortfolios } from "../workspaces/portfolios";
import type { Place } from "../workspaces/types";
import { isPiece } from "../workspaces/types";
import { marketDrops, marketMove, MOST_LOOKS, readDay, unsure, type Answers, type Day, type Look } from "./day";
import { Drops } from "./Drops";
import { closeLooks, done, useDay } from "./server";
import styles from "./today.module.css";

const AGENTS = ["gym", "ask", "workflow"] as const;

/** The first page: what the day did to the person's money, and the few things that want a look. */
export function TodayPage() {
  const { name, ...rest } = usePortfolios(true), visit = useVisit();
  const place: Place = { key: "", url: new URLSearchParams(), portfolio: name, ...rest };
  const board = useAsked({ capability: "market.board", given: {} });
  if (place.portfolio) return <Mine key={place.portfolio} place={place} board={board} />;
  if (place.lost) return <Head question={MINE} says="What you own could not be read."><Failed error={new Error(place.lost)} /></Head>;
  // Which question it is depends on what is saved, so no title comes before that is known.
  if (place.reading || !visit.known) return <Reads />;
  if (visit.at === 0) return <FirstPage />;
  return <Market place={place} board={board} />;
}

const MINE = "What did the day do to my money?";
const Reads = () => <div className={styles.blank}><Core size={132} state="reaches" toward={0.25} label="Reading the last close" /></div>;
/** Why there is no board. The whole reason is one press away. */
const closed = (run: Run | undefined) => (run?.result?.reason_code?.startsWith("right_missing") ? "Only the owner of this Finbuzz may see these prices." : "The last close could not be read.");
const said = ({ run }: Asked): Answer | null => (run ? answerOf(run) : null);
const waits = (all: Asked[]) => all.some((a) => a.state === "working" || a.state === "reading");

function Mine({ place, board }: { place: Place; board: Asked }) {
  const given = { portfolio: place.portfolio };
  const daily = useAsked({ capability: "report.daily", given: {} }), health = useAsked({ capability: "portfolio.health", given });
  const ideas = useAsked({ capability: "portfolio.ideas", given }), momentum = useAsked({ capability: "portfolio.momentum", given }), events = useAsked(place.portfolio === ALL ? null : { capability: "risk.events", given });
  const answers: Answers = { board: said(board), daily: said(daily), health: said(health), ideas: said(ideas), momentum: said(momentum), events: said(events) };
  const symbols = rowsOf(answers.health, "Holdings").map((r) => words(r.Symbol)).filter(Boolean);
  const names = useQuery({ queryKey: ["names", place.market, symbols], queryFn: () => api.names(symbols, place.market), enabled: symbols.length > 0, staleTime: Infinity });
  const called = Object.fromEntries((names.data ?? []).map((n) => [n.symbol, n.name]));
  const seen = readDay(answers, place.portfolio, called, today());
  const [near, setNear] = useState("");
  useMood(seen.mood);
  // The words come once they are whole: a sentence that changes while one reads it is not trusted.
  const reads = waits([daily, health, board]) && !(answers.daily && answers.health);

  const day = useDay(), looks = useFirst([...seen.looks, ...closeLooks(day).filter((l) => !l.symbol || !seen.looks.some((s) => s.symbol === l.symbol))]), job = jobOf("day", KEYS.day.agent.task.replace("Example", place.portfolio));
  return (
    <Head question={MINE} says={reads ? "Reading the last close." : seen.says} work={<Work id={daily.run?.id} job={job} />} figure={seen.figure && <Figure of={seen.figure} />} extra={<Picker place={place} />}>
      {reads || names.isLoading ? <Reads />
        : seen.drops.length > 0 && <Drops drops={seen.drops} near={near} onNear={setNear} bar="Where it stood the day before" to={(d) => `/app/research/share/${encodeURIComponent(d.symbol)}`} />}
      {(seen.more > 0 || seen.warning) && !reads && <p className={styles.aside}>{seen.warning}{seen.more > 0 && ` ${seen.more} smaller holdings are not in the picture.`}</p>}
      <Looks looks={looks} near={near} onNear={setNear} waits={waits([health, ideas, momentum, events])} missing={unsure(answers)} />
      <Behind parts={[...done(day), { name: "Every figure", show: () => <Every answers={answers} names={called} /> }, more(place)]} />
    </Head>
  );
}

/** Nothing is saved as owned yet: then the markets themselves, in silver. */
function Market({ place, board }: { place: Place; board: Asked }) {
  const answer = said(board), move = marketMove(answer), drops = marketDrops(answer);
  const [near, setNear] = useState("");
  useMood(move ? Math.max(-1, Math.min(1, move.move / 1.5)) : 0);
  const reads = waits([board]);
  return (
    <Head question="What happened in the market?" work={<Work id={board.run?.id} />} says={reads ? "Reading the last close." : answer ? readDay({ board: answer }, "").says : closed(board.run)}>
      {drops.length ? <Drops drops={drops} gold={false} near={near} onNear={setNear} bar="Where each stood the day before" />
        : reads ? <Reads /> : <div className={styles.blank}><Core size={132} state="refused" label /></div>}
      <section className={styles.looks} aria-label="What to do now">
        <div className={`slab over ${styles.first} arrive`} style={{ "--n": 7 }}><div><h2>What did it do to your money?</h2><p>Add what you own, and it hangs here in gold.</p></div><MainLink to="/app/c/portfolio.save">Add what I own</MainLink></div>
      </section>
      <Behind parts={[more(place)]} />
    </Head>
  );
}

function Head({ question, says, figure, extra, work, children }: { question: string; says: string; figure?: ReactNode; extra?: ReactNode; work?: ReactNode; children: ReactNode }) {
  useTitle("Today");
  return (
    <article className={styles.today}>
      <header className={styles.head}>
        <div><h1><Focus>{question}</Focus></h1><p className={`${styles.says} arrive`} style={{ "--n": 2 }} aria-live="polite">{says}</p>{extra}</div>
        {figure}
      </header>
      {work}
      {children}
    </article>
  );
}

const Figure = ({ of }: { of: NonNullable<Day["figure"]> }) => (
  <p className={`${styles.figure} arrive`} style={{ "--n": 1 }}>
    <b className={["loss", "", "gain"][of.way + 1]}>{of.text}</b>
    <span>{["lost", "no change", "gained"][of.way + 1]}{of.when && ` on ${of.when}`}</span>
  </p>
);

function Looks({ looks, near, onNear, waits: reads, missing }: { looks: Look[]; near: string; onNear: (symbol: string) => void; waits: boolean; missing: string[] }) {
  const [first, ...others] = looks;
  if (!first) {
    if (reads) return <p className={styles.aside} role="status">Comparing it with your own rules.</p>;
    return <p className={styles.aside}>{missing.length ? `Could not check ${list(missing)}.` : "Nothing needs you today. Every rule of yours is kept."}</p>;
  }
  const on = (look: Look) => (look.symbol ? { onPointerEnter: () => onNear(look.symbol), onPointerLeave: () => onNear(""), onFocus: () => onNear(look.symbol), onBlur: () => onNear("") } : {});
  return (
    <section className={styles.looks} aria-label="What to look at">
      <div className={`slab over ${styles.first} arrive`} style={{ "--n": 8 }} data-near={first.symbol && near === first.symbol ? "" : undefined} {...on(first)}>
        <div><h2>{first.what}</h2><p>{first.why}</p></div>
        <MainLink to={first.to}>{first.act}</MainLink>
      </div>
      {others.length > 0 && (
        <ul className={styles.others}>
          {others.map((l, n) => (
            <li key={l.what} className="arrive" style={{ "--n": 9 + n }}>
              <Link to={l.to} viewTransition data-near={l.symbol && near === l.symbol ? "" : undefined} {...on(l)}><b>{l.what}</b><span>{l.why}</span><em>{l.act}<Icon name="right" /></em></Link>
            </li>
          ))}
        </ul>
      )}
      {missing.length > 0 && !reads && <p className={styles.aside}>Could not check {list(missing)}.</p>}
    </section>
  );
}
const list = (all: string[]) => (all.length > 1 ? `${all.slice(0, -1).join(", ")} and ${all.at(-1)}` : all[0] ?? "");

/** Who worked this out. While an agent works on a job of the person, the line follows that. */
function Work({ id, job }: { id?: string | undefined; job?: Job }) {
  const runs = useQuery({ queryKey: ["runs", ...AGENTS], queryFn: () => api.runsOf(...AGENTS) }), last = runs.data?.[0];
  const open = last && isOpen(last) ? last.id : undefined;
  return <div className={styles.work}><Silver id={open ?? id ?? ""} works="Reading the last close" job={job} /></div>;
}

/** What waits for a yes comes before everything else that wants a look. */
function useFirst(looks: Look[]): Look[] {
  const asked = useApprovals().data;
  if (!asked?.length) return looks.slice(0, MOST_LOOKS);
  return [{ what: "Your agents wait for your yes", why: asked[0]!.says, act: "Look at it", to: "/app/approvals", symbol: "", own: true }, ...looks].slice(0, MOST_LOOKS);
}

/** News, dates, the market in words, the practice account: read only when somebody opens it. */
const HERE = ["report.daily"];
const others = whole.panels.filter((p) => !isPiece(p) && !HERE.includes(p.capability));
const more = (place: Place) => ({ name: "News, dates ahead and the market in words", show: () => <Panels panels={others} place={place} /> });

function Every({ answers, names }: { answers: Answers; names: Record<string, string> }) {
  const held = rowsOf(answers.health, "Holdings"), moves = new Map(rowsOf(answers.daily, "Largest moves").map((r) => [r.Symbol, r.Move]));
  const about = [answers.daily, answers.health].filter((a) => !!a), coin = coinOf(answers.health?.market);
  if (!held.length) return <p className="quiet">These figures could not be read.</p>;
  return (
    <div className="stack">
      <div className="t-wrap" tabIndex={0} role="region" aria-label="Every figure of the day">
            <table className="t">
              <thead><tr><th scope="col">Share</th><th scope="col" className="n">Since the close before</th><th scope="col" className="n">Worth</th><th scope="col" className="n">Part of your money</th><th scope="col" className="n">Price</th><th scope="col">Price of</th></tr></thead>
              <tbody>{held.map((r) => (
                <tr key={words(r.Symbol)}>
                  <th scope="row">{names[words(r.Symbol)] ?? words(r.Symbol)}</th>
                  <td className="n">{moves.has(r.Symbol!) ? <span className={["loss", "", "gain"][direction(moves.get(r.Symbol!)) + 1]}>{change(moves.get(r.Symbol!), "%")}</span> : <span className="unknown">not known</span>}</td>
                  <td className="n">{money(r.Value, coin)}</td><td className="n">{percent(r.Share)}</td><td className="n">{money(r.Price, coin)}</td><td>{day(words(r["Price of"]))}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
      {about.flatMap((a) => a!.notes).map((n) => <p key={n} className="small quiet">{n}</p>)}
    </div>
  );
}
