import { useState } from "react";
import { useNavigate } from "react-router";
import { AnswerTable } from "../capability/AnswerTable";
import type { Answer } from "../api/types";
import { rows, text } from "../faces/portfolio/answer";
import { Face } from "../faces/portfolio/Face";
import { wantsStill } from "../land/view";
import { answerOf } from "../lib/answer";
import { Failed } from "../lib/States";
import { useNames } from "../lib/useNames";
import { MainLink } from "../metal/Main";
import { Steps, type Part, type Step } from "../page/Feature";
import { Page, Picture } from "../page/Page";
import { SilverOf } from "../run/Silver";
import { About } from "../guide/About";
import { KEYS } from "../guide/features";
import { Fits, jobOf } from "../page/FeaturePage";
import { useAsked } from "../workspaces/asked";
import { Panels } from "../workspaces/Panels";
import { LimitsNow, Picker, SAVE } from "../workspaces/PortfolioParts";
import { usePortfolios } from "../workspaces/portfolios";
import type { Held, Panel, Place } from "../workspaces/types";
import { Waits } from "../page/Waits";

const QUESTION = KEYS.portfolio.question;
const TABLE = ["Symbol", "Quantity", "Price", "Value", "Share", "Gain on paper"];
const ofIt = ({ portfolio }: Place) => (portfolio ? { portfolio } : null);
const about = (capability: string, title: string, show: Panel["show"], more: Partial<Panel> = {}): Panel => ({ capability, title, given: ofIt, show, needs: SAVE, ...more });
const TRADES = { says: "", link: { text: "Save the holdings again with your trades", to: "/app/c/portfolio.save" } };

/** What each word under the picture opens. A service is only asked when somebody opens it. */
const RISK: Held[] = [
  about("portfolio.health", "Each share's part of the risk", "table:Where the risk comes from", { span: 1 }),
  about("portfolio.health", "Sectors", "table:Sectors", { only: ["Sector", "Holdings", "Value", "Share"], span: 1 }),
  about("portfolio.hidden", "Hidden bets", ["headline", "table:Move together", "table:Same business group"], { span: 1 }),
  about("risk.days_to_exit", "How fast you could sell", ["headline", "facts"], { only: ["Slowest holding", "Holdings above your limit of days"], span: 1 }),
];
const DID: Held[] = [
  about("portfolio.returns", "Return of the holdings", ["headline", "facts"], { first: TRADES, span: 1 }),
  { capability: "journal.results", title: "Finished trades, after charges", given: () => ({}), show: ["headline", "table:By type of trade"], span: 1 },
  about("portfolio.momentum", "Weak and strong", ["headline", "table:Momentum"], { only: ["Symbol", "3 months", "6 months", "12 months", "State"] }),
];
const COMES: Held[] = [
  { capability: "risk.events", title: "Due soon", given: ofIt, show: "table:Events", needs: SAVE },
  about("portfolio.ideas", "Why you hold them", ["headline", "table:Ideas and holdings"], { only: ["Symbol", "State", "Price", "Stop", "Target", "Look again on"], money: ["Price", "Stop", "Target"] }),
  { capability: "income.review", title: "Dividends and interest", given: () => null, when: "last", show: ["headline", "facts"], first: { says: "This needs your holdings typed in, or a statement.", link: { text: "Review the income", to: "/app/c/income.review" } } },
];

export function PortfolioPage() {
  const place = usePortfolios(true, true), { name } = place;
  const health = useAsked(name ? { capability: "portfolio.health", given: { portfolio: name } } : null);
  const falls = useAsked(name ? { capability: "risk.crisis_replay", given: { portfolio: name, crisis: "all" } } : null);
  const answer = health.run ? answerOf(health.run) : null, past = falls.run ? answerOf(falls.run) : null;
  const held = rows(answer ?? undefined, "Holdings").map((r) => text(r.Symbol));
  const names = useNames(held, answer?.market);
  const [bad, setBad] = useState(false);
  const go = useNavigate();
  const here: Place = { key: "", url: new URLSearchParams(), portfolio: name, held: place.held, market: place.market, names: place.names, plans: place.plans, reading: place.reading, lost: place.lost };
  const planned = place.plans.includes(name);
  const lead = place.names.length > 1 || planned ? <div className="row"><Picker place={here} />{planned && <span className="chip">A plan, not what you own</span>}</div> : undefined;

  if (!name && !place.reading) return (
    <Page question={QUESTION} close>
      {place.lost
        ? <Failed error={new Error(place.lost)} />
        : <Waits says="Put in what you own, and see what a bad year would leave of it."><MainLink to="/app/c/portfolio.save">Put in what I own</MainLink></Waits>}
    </Page>
  );
  const over = answer ? largest(answer, names) : null;
  return (
    <Page question={QUESTION} lead={lead} close mood={bad ? -1 : 0}>
      {health.error && <Failed error={health.error} again={health.again} />}
      {answer
        ? <Picture label="What you own, and what a fall would leave of it">
            <Fits>
            <SilverOf id={(bad && falls.run ? falls.run : health.run!).id} job={jobOf("portfolio")} works="Adding up">
            <Face answer={answer} more={{ "portfolio.health": answer, ...(past && { "risk.crisis_replay": past }) }} names={names} still={wantsStill()}
              onTry={({ fall }) => setBad(!!fall)} onOpen={({ id }) => void go(`/app/research/share/${encodeURIComponent(id)}`, { viewTransition: true })} />
            </SilverOf>
            </Fits>
          </Picture>
        : health.run ? <Failed error={new Error(health.run.reason || health.run.state)} again={health.again} /> : !health.error && <Waits works="Adding up what you own" />}
      {answer && <>
        <Steps run={health.run} steps={stepsFrom(over)} more={{ answer, parts: behind(answer, here) }} />
      </>}
    </Page>
  );
}

/** The share that breaks the person's limit, or else the usual mark, by its name. */
function largest(answer: Answer, names: Record<string, string>): string | null {
  const [mine] = (answer.data.account_limit as { above?: string[] } | undefined)?.above ?? [];
  if (mine) return names[mine] ?? mine;
  const limit = (answer.data.limits as { limit?: { what?: string }; status?: string }[] | undefined)?.find((l) => l.limit?.what === "one_holding");
  const first = rows(answer, "Holdings").sort((a, b) => Number(b.Share) - Number(a.Share))[0];
  return limit?.status === "broken" && first ? names[text(first.Symbol)] ?? text(first.Symbol) : null;
}

const stepsFrom = (over: string | null): Step[] => [
  { name: over ? `Bring ${over} down` : "Check the balance", to: "/app/portfolio/build" },
  { name: "See what protection costs", to: "/app/portfolio/options" },
  { name: "Change what I own", to: "/app/c/portfolio.save" },
];

function behind(answer: Answer, place: Place): Part[] {
  const holdings = answer.tables.find((t) => t.title === "Holdings");
  const kept = holdings && TABLE.map((c) => holdings.columns.indexOf(c)).filter((n) => n >= 0);
  const panels = (all: Held[]) => () => <Panels panels={all} place={place} plain />;
  return [
    ...(holdings && kept ? [{
      name: "Every holding",
      show: () => <AnswerTable table={{ ...holdings, title: "Holdings", columns: kept.map((n) => holdings.columns[n]!), units: holdings.units.length ? kept.map((n) => holdings.units[n]!) : [], rows: holdings.rows.map((r) => kept.map((n) => r[n]!)) }} market={answer.market} />,
    }] : []),
    { name: areTheyMine(answer) ? "My limits" : "Usual marks", show: () => <LimitsNow answer={answer} /> },
    { name: "Where the risk sits", show: panels(RISK) },
    { name: "How it did", show: panels(DID) },
    { name: "What comes next", show: panels(COMES) },
    { name: "How this works", show: () => <About feature="portfolio" /> },
  ];
}
const areTheyMine = (answer: Answer) => answer.data.own_limits === true;
