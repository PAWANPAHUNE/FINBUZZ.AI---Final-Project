import { KEYS, type FeatureKey } from "../guide/features";
import { FEATURE_AT } from "../shell/menu";

/* Where a service lives. The ones that a feature works out have their page there, with the picture of
   that feature: whoever comes by the list of services, by a link or by a saved answer sees the same page. */

/** The looks of the pages in portfolio/, lab/ and research/, in their order: the first one of a page needs no name in the address. */
export const LOOKS: Partial<Record<FeatureKey, string[]>> = {
  size: ["risk.position_size", "risk.true_cost"],
  build: ["portfolio.build", "portfolio.contribute", "portfolio.rebalance"],
  goals: ["goals.plan", "goals.retire", "sums.sip"],
  tax: ["tax.india", "income.compare"],
  options: ["options.protect", "options.strategy", "options.expiry"],
  journal: ["journal.idea", "journal.new_idea", "journal.results", "risk.trade_coach"],
  test: ["backtest.run", "backtest.robust", "backtest.evidence"],
  market: ["market.breadth"], sectors: ["sectors.rotation"], news: ["news.monitor"],
};

/** Pages of the shell that show a service better than its own page would. */
const ELSEWHERE: Record<string, string> = { "risk.switch": "/app/settings/stop" };

/** The address of a service, with what the address holds already. "" when it has no page but its own. */
export function homeOf(id: string, search = ""): string {
  const found = (Object.entries(LOOKS) as [FeatureKey, string[]][]).find(([, ids]) => ids.includes(id));
  if (ELSEWHERE[id]) return ELSEWHERE[id];
  // Rules of another run go into a box that only the page of the service itself fills.
  if (!found || new URLSearchParams(search).has("rules")) return "";
  const params = new URLSearchParams(search);
  if (found[1][0] !== id) params.set("look", id);
  const rest = params.toString();
  return `${FEATURE_AT[found[0]]}${rest && `?${rest}`}`;
}

/** The feature that uses a service, for the way to its page and for the agent that knows the work. */
export const featureOf = (id: string): FeatureKey | undefined =>
  (Object.keys(KEYS) as FeatureKey[]).find((k) => k !== "gym" && KEYS[k].behind.services.some((s) => s.id === id));

/** A model takes part in these. Nothing starts before the person presses the button. homes.test.ts reads the
 *  services themselves, so that a new one cannot be forgotten. */
export const ASKS = new Set([
  "files.explain", "gym.find_evidence", "gym.navigate", "gym.task", "macro.scenario_review", "portfolio.ask", "portfolio.build", "portfolio.contribute", "portfolio.rebalance", "portfolio.read_limits",
  "research.ask_filings", "research.compare_filings", "research.debate", "research.find_promises", "research.read_offer", "charts.from_picture", "screens.read_filter", "strategy.from_words",
  "studio.agent_exam", "studio.draft_skill", "studio.review_skill", "studio.test_skill",
]);
/** They only read, and yet a press should be the person's: they take in files or make one. */
export const BY_HAND = new Set(["data.import", "report.make", "report.daily"]);
