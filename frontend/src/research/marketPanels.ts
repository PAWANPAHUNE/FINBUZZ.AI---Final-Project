import { Brief } from "../workspaces/DayParts";
import type { Held, Place } from "../workspaces/types";

/** The place of panels that are not about what the person owns. */
export const NOWHERE: Place = { key: "", url: new URLSearchParams(), portfolio: "", held: [], market: "IN", names: [], plans: [], reading: false, lost: "" };

/* What else the services say about the market on the same day. Each is asked only when it is opened. */
const usual = () => ({});

export const ENDED: Held[] = [
  { capability: "market.board", title: "How the markets ended", given: usual, show: ["headline", "table:How the markets ended"], only: ["Market", "Value", "Move", "In", "Day"], span: 1 },
  { capability: "sectors.flows", title: "Foreign funds and Indian institutions", given: usual, show: ["headline", "facts"], span: 1 },
  { capability: "market.closing_review", title: "The last closing review", given: usual, show: "headline", draw: Brief },
];
export const SIGNS: Held[] = [
  { capability: "market.distribution_days", title: "Days of heavy selling", given: usual, show: ["headline", "table:Counts"], only: ["Index", "In 5 days", "In 15 days", "In 25 days", "Risk"], span: 1 },
  { capability: "market.follow_through", title: "Did the rally hold?", given: usual, show: ["headline", "facts"], only: ["Market status", "Follow-through day", "Trading days since"], span: 1 },
  { capability: "market.top_risk", title: "Signs of a top", given: () => ({ index: "NIFTY50" }), show: ["headline", "table:Parts of the score"], only: ["Part", "Score", "What it says"], span: 1 },
  { capability: "market.regime_daily", title: "All scores together", given: usual, show: ["headline", "table:Scores, 0 bad to 100 good"], span: 1 },
];
export const ECONOMY: Held[] = [
  { capability: "macro.regime", title: "Kind of market", given: usual, show: ["headline", "facts"], only: ["Kind of market", "Certainty", "State of the change"] },
  { capability: "macro.board", title: "The economy", given: usual, show: "table:Where each stands", only: ["Figure", "Value", "Unit", "For", "Before", "Direction"], refresh: 12 * 3600 },
];
