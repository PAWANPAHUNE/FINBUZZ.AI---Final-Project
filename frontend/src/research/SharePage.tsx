import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import type { Answer } from "../api/types";
import { AnswerTable } from "../capability/AnswerTable";
import { Facts } from "../capability/AnswerView";
import { ChartView } from "../charts/ChartView";
import { Face } from "../faces/share/Face";
import { planOf, readShare } from "../faces/share/read";
import { About } from "../guide/About";
import { wantsStill } from "../land/view";
import { answerOf } from "../lib/answer";
import { rough } from "../lib/figures";
import { Failed } from "../lib/States";
import { useNames } from "../lib/useNames";
import { Steps, Warn, type Part } from "../page/Feature";
import { Page, Picture } from "../page/Page";
import { Waits } from "../page/Waits";
import { SilverOf } from "../run/Silver";
import { useAsked, useProgress } from "../workspaces/asked";
import { factOf, rowsOf } from "../workspaces/cells";
import { shareAt } from "../workspaces/Glance";
import { Panels } from "../workspaces/Panels";
import { usePortfolios } from "../workspaces/portfolios";
import { symbolOf } from "../workspaces/ShareParts";
import type { Held, Place } from "../workspaces/types";
import { ShareBox } from "./ShareBox";
import { MINE, NEWS, READINGS } from "./sharePanels";
import styles from "./research.module.css";
import { called, jobOf, telling } from "./words";

/** A share by its address, or the place to choose one. */
export function SharePage() {
  const { key = "" } = useParams(), symbol = symbolOf(key);
  return symbol ? <One key={symbol} symbol={symbol} /> : <Choose wrong={key} />;
}

function Choose({ wrong }: { wrong: string }) {
  const go = useNavigate(), { held, market } = usePortfolios(true), names = useNames(held, market);
  return (
    <Page question="Which share shall we look into?" title="One share">
      <div className={styles.choose}>
        {wrong && <Warn>“{wrong.slice(0, 40)}” is no symbol of a share.</Warn>}
        <ShareBox big label="Name of a company" onPick={(symbol, at) => void go(shareAt(symbol, at), { viewTransition: true })} />
        {held.length > 0 && <ul className={styles.mine} aria-label="The shares you own">{held.map((s) => <li key={s}><Link to={shareAt(s, market)} viewTransition>{names[s] ?? s}</Link></li>)}</ul>}
      </div>
    </Page>
  );
}

function One({ symbol }: { symbol: string }) {
  const go = useNavigate(), [url] = useSearchParams(), market = url.get("market") === "US" ? "US" : "IN";
  const given = { symbol, ...(market === "US" ? { market } : {}) };
  const book = usePortfolios(true), name = useNames([symbol], market)[symbol] ?? symbol;
  // The chart is there at once, the accounts take their time: the picture begins with the price.
  const look = useAsked({ capability: "charts.look", given }), company = useAsked({ capability: "research.company", given }), fair = useAsked({ capability: "research.fair_value", given });
  const says = useProgress({ capability: "research.company", given });
  const [prices, report, value] = [look, company, fair].map((a) => (a.run ? answerOf(a.run) : null));
  const answer = prices ?? report, more = { ...(report && { "research.company": report }), ...(value && { "research.fair_value": value }) };
  const place: Place = { key: symbol, url, portfolio: book.name, held: book.held, market: book.market, names: book.names, plans: book.plans, reading: book.reading, lost: book.lost };
  const busy = [company, fair].some((a) => a.state === "working" || a.state === "reading");
  const failed = [look, company].every((a) => a.state === "failed" || (a.state === "there" && !answerOf(a.run!)));
  const view = answer && readShare(answer, more), who = called(symbol, name);
  const plan = planOf(symbol, prices, view?.price.at);

  return (
    <Page question={`Is ${name} worth its price?`} title={name} close lead={<ShareBox onPick={(s, m) => void go(shareAt(s, m), { viewTransition: true })} />}>
      {answer
        ? <Picture label={`The price of ${name}, and what its business supports`}>
            <SilverOf id={telling([company.run, look.run, fair.run])!.id} job={jobOf("share", who)} works="Reading">
            <Face answer={answer} more={more} still={wantsStill()} works={busy ? "Now comparing the price with what the business earns." : undefined} mine={<Own place={place} market={market} />} />
            </SilverOf>
          </Picture>
        : failed ? <Failed error={look.error ?? company.error ?? new Error(look.run?.reason || company.run?.reason || "No figures came back")} again={() => { look.again(); company.again(); }} />
        : <Waits works={says && !says.startsWith("Working on:") ? says : `Reading the prices of ${name}`} />}
      {view?.alarm && !busy && <Warn>{view.alarm}</Warn>}
      {answer && <>
        <Steps run={company.run} more={{ answer: report ?? answer, parts: behind(place, view?.warnings ?? [], view?.notDone ?? [], report, value) }} steps={[
          { name: "Work out how many to buy", to: "/app/portfolio/size", state: { again: plan } },
          { name: "Ask its own documents", to: "/app/research/evidence?look=research.find_in_filings", state: { again: { symbols: symbol, question: "What are the largest risks?" } } },
          { name: "Write the idea down", to: "/app/c/journal.new_idea", state: { again: { symbol, ...(plan.entry && { planned_entry: plan.entry }), ...(plan.stop && { stop: plan.stop }), ...(market === "US" && { market }) } } },
        ]} />
      </>}
    </Page>
  );
}

/** What the person has in it, in the colour of what is theirs. */
function Own({ place, market }: { place: Place; market: string }) {
  const { run } = useAsked(place.portfolio && place.held.includes(place.key) && place.market === market ? { capability: "portfolio.health", given: { portfolio: place.portfolio } } : null);
  const answer = run && answerOf(run), row = answer && rowsOf(answer, "Holdings").find((r) => r.Symbol === place.key);
  if (!row) return null;
  return <Link className={styles.own} to="/app/portfolio" viewTransition>You own {rough(row.Value, answer.market === "US" ? "USD" : "INR")} of it</Link>;
}

function behind(place: Place, warnings: { title: string; text: string }[], notDone: string[], report: Answer | null | undefined, value: Answer | null | undefined): Part[] {
  const panels = (all: Held[]) => () => <Panels panels={all} place={place} plain />;
  const years = report?.tables.find((t) => t.title === "Year by year"), chart = report?.charts.find((c) => c.title === "Sales and net profit");
  const worth = value?.tables.filter((t) => t.title.startsWith("Value of one share") && !t.title.includes("does not fit") || t.title.startsWith("Price on profit against")) ?? [];
  const facts = ["Price on profit", "Growth of sales", "Net profit kept from sales", "Return on owners' money", "Debt on owners' money"].flatMap((l) => factOf(report, l) ?? []);
  return [
    ...(warnings.length || notDone.length ? [{ name: "Warnings", show: () => <Careful warnings={warnings} notDone={notDone} /> }] : []),
    ...(years || facts.length ? [{ name: "Its accounts", show: () => <>
      {facts.length > 0 && <Facts facts={facts} known={report!.status} market={report!.market} />}
      {chart && <ChartView chart={chart} known={report!.status} level="h3" />}
      {years && <AnswerTable table={years} market={report!.market} known={report!.status} level="h3" />}
    </> }] : []),
    ...(worth.length ? [{ name: "What it is worth", show: () => <>{worth.map((t) => <AnswerTable key={t.title} table={t} market={value!.market} known={value!.status} level="h3" />)}</> }] : []),
    { name: "My trades on its chart", show: panels(MINE) },
    { name: "News and more", show: panels([...NEWS, ...READINGS]) },
    { name: "How this works", show: () => <About feature="share" /> },
  ];
}

const Careful = ({ warnings, notDone }: { warnings: { title: string; text: string }[]; notDone: string[] }) => (
  <ul className={styles.warnings}>
    {warnings.map((w) => <li key={w.title}><h3>{w.title}</h3><p>{w.text}</p></li>)}
    {notDone.length > 0 && <li><h3>Not looked at</h3><p>{notDone.join(". ")}. Silence about these is not good news.</p></li>}
  </ul>
);
