import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { api } from "../api/client";
import type { Today } from "../api/types";
import { money, moment, percent } from "../lib/figures";
import { Icon } from "../lib/Icon";
import type { Part } from "../page/Feature";
import { answerAt } from "../page/answerAt";
import type { Look } from "./day";

/** The day as the server reads it from what is saved. It starts nothing. */
export const useDay = () => useQuery({ queryKey: ["today"], queryFn: api.today }).data;

/** The rules that nothing else on the page checks: a stop that is close, and a day that changes the tax. */
export function closeLooks(day: Today | undefined): Look[] {
  return (day?.look_at ?? []).flatMap((l): Look[] => {
    const known = l.figure && Number(l.figure.value) > 0 ? l.figure : null;
    // A stop that is passed stands on the page already, from the journal.
    if (l.rule === "near_stop" && known) return [{ what: l.title, why: `${percent(known.value)} above your stop`, act: "See your idea", to: withId(l.opens, "idea", l.brings.idea), symbol: "", own: true }];
    if (l.rule === "tax_from" && known) return [{ what: l.title, why: `${money(known.value)} gain, taxed less from then on`, act: "See the tax by day", to: withId(l.opens, "symbol", l.brings.symbol), symbol: String(l.brings.symbol ?? ""), own: false }];
    return [];
  });
}
/** An id or a symbol may stand in the address, an amount never. */
const withId = (service: string, name: string, value: unknown) => {
  const at = answerAt(service);
  return value ? `${at}${at.includes("?") ? "&" : "?"}${name}=${encodeURIComponent(String(value))}` : at;
};

/** What was done while the person was away. Nothing, when nothing was. */
export function done(day: Today | undefined): Part[] {
  if (!day?.since.length) return [];
  return [{ name: "What your agents did", show: () => (
    <>
      <ul className="lines">{day.since.map((s) => <li key={s.run}><Link className="line" to={`/app/runs/${s.run}`} viewTransition><Icon name="right" /><span><strong>{s.title}</strong> <span className="quiet">{s.says || s.state}</span></span><span className="when">{moment(s.at)}</span></Link></li>)}</ul>
      {day.more_since > 0 && <p className="quiet"><Link to="/app/agents/earlier" viewTransition>{day.more_since} more since yesterday</Link></p>}
    </>
  ) }];
}
