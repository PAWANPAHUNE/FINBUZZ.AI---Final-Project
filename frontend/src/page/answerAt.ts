import { FEATURE_AT } from "../shell/menu";

/** The services that a feature's own page shows. Every other one has its form under /app/c. */
export const SHOWN: Record<string, string> = Object.fromEntries(Object.entries({
  market: ["market.breadth"], sectors: ["sectors.rotation"], news: ["news.monitor"], find: ["screens.filter", "screens.read_filter"],
  evidence: ["files.check_text", "research.find_in_filings", "files.explain"],
  size: ["risk.position_size", "risk.true_cost"], build: ["portfolio.build", "portfolio.contribute", "portfolio.rebalance"],
  options: ["options.protect", "options.strategy", "options.expiry"], goals: ["goals.plan", "goals.retire", "sums.sip"],
  tax: ["tax.india", "income.compare"], test: ["backtest.run", "backtest.robust", "backtest.evidence"],
  journal: ["journal.idea", "journal.new_idea", "journal.results", "risk.trade_coach"],
}).flatMap(([key, services]) => services.map((s) => [s, FEATURE_AT[key]!])));

/** The page of a service, with the answer of a run on it. Only the id of the run is in the address. */
export function answerAt(service: string, run = ""): string {
  const result = run && `result=${encodeURIComponent(run)}`, own = SHOWN[service];
  return own ? `${own}?look=${service}${result && `&${result}`}` : `/app/c/${service}${result && `?${result}`}`;
}
