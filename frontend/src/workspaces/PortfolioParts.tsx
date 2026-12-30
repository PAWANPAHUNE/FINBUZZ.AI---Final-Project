import { Link } from "react-router";
import { figure } from "../lib/figures";
import { Icon } from "../lib/Icon";
import { areOwn, Limits, limitsOf } from "./Limits";
import { ALL, choose } from "./portfolios";
import type { Drawn, Place, Step } from "./types";

export const SAVE: Step = { says: "No holdings are saved yet.", link: { text: "Save a portfolio", to: "/app/c/portfolio.save" } };

/** Only when there is something to choose. */
export function Picker({ place }: { place: Place }) {
  const { names, plans } = place;
  if (names.length < 2) return null;
  return (
    <div className="row">
      <label className="small" htmlFor="which">Portfolio</label>
      <span className="select">
        <select className="input" id="which" value={place.portfolio} onChange={(e) => choose(e.target.value)}>
          {names.map((n) => <option key={n} value={n}>{n}{plans.includes(n) && " (a plan)"}</option>)}
          {names.filter((n) => !plans.includes(n)).length > 1 && <option value={ALL}>All together</option>}
        </select>
        <Icon name="open" />
      </span>
    </div>
  );
}

export function PortfolioHead({ place }: { place: Place }) {
  return (
    <div className="head">
      <div className="row"><h1>{place.portfolio === ALL ? "All portfolios" : place.portfolio || "Portfolio"}</h1>{place.plans.includes(place.portfolio) && <span className="chip">A plan, not what you own</span>}</div>
      <div className="row">
        <Picker place={place} />
        <Link className="button second" to="/app/c/portfolio.save" viewTransition>Save holdings</Link>
      </div>
    </div>
  );
}

/** Every limit against where it stands, broken ones first. */
export function LimitsNow({ answer }: Pick<Drawn, "answer">) {
  const limits = limitsOf(answer), own = areOwn(answer);
  if (!limits.length) return <p className="quiet">No limit is set for this portfolio, so none can be broken. <Link to="/app/c/portfolio.save" viewTransition>Save it with limits</Link></p>;
  const broken = limits.filter((l) => l.status === "broken").length;
  return (
    <>
      {broken > 0 && own && <p><strong>{figure(broken)} of {figure(limits.length)} limits {broken === 1 ? "is" : "are"} broken.</strong></p>}
      {!own && <p className="quiet">You have set no limits. These are marks that many people use; nobody checked that they fit you. <Link to="/app/c/portfolio.save" viewTransition>Set your own</Link></p>}
      <Limits limits={limits} own={own} />
    </>
  );
}
