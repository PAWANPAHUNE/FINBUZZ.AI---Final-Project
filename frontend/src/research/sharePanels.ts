import { Holding, inMarket, marketOf, PriceChart, since, Strength, Trades, Why } from "../workspaces/ShareParts";
import { SAVE } from "../workspaces/PortfolioParts";
import type { Held, Panel, Place } from "../workspaces/types";

const many = ({ key }: Place) => ({ symbols: [key] }), single = ({ key }: Place) => ({ symbol: key });
const here = (place: Place) => ({ symbol: place.key, ...inMarket(place) }), list = (place: Place) => ({ symbols: [place.key], ...inMarket(place) });
/** These services take no market and read India. The same letters are another company in New York. */
const indian = (given: Panel["given"]): Pick<Panel, "given" | "needs"> => ({
  given: (place) => (marketOf(place) === "IN" ? given(place) : null), needs: { says: "This is read for Indian shares only." },
});
const owned = ({ portfolio }: Place) => (portfolio ? { portfolio } : null);

/** The chart day by day with what is the person's own on it, and what they wrote about the share. */
export const MINE: Held[] = [
  { capability: "data.prices", title: "Your trades on its chart", given: (place) => ({ ...here(place), ...since(place) }), show: "answer", draw: PriceChart },
  { capability: "journal.ideas", title: "Your trades", given: single, show: "answer", draw: Trades, span: 1 },
  { capability: "portfolio.health", title: "What you hold of it", given: owned, show: "answer", draw: Holding, needs: SAVE, first: SAVE, under: true },
  { capability: "journal.ideas", title: "Why", given: single, show: "answer", draw: Why, span: 1 },
];

export const NEWS: Held[] = [
  { capability: "news.monitor", title: "News", ...indian(many), show: ["table:Events, the weightiest first"], only: ["First told", "Headline", "Share moved"], most: 6 },
  { capability: "news.calendar", title: "Ahead", ...indian(many), show: "table:Events by day", only: ["Day", "Event"], most: 6, span: 1 },
  { capability: "news.reactions", title: "How it took its results", ...indian(many), show: ["headline", "facts"], span: 1 },
];

export const READINGS: Held[] = [
  { capability: "charts.look", title: "Prices at which it turned", given: here, show: ["facts", "table:Levels, highest first"], span: 1 },
  { capability: "risk.drawdown", title: "Below its highest close", given: here, show: ["chart:Below the highest value so far", "facts"], only: ["Worst fall", "Lowest day", "Below the high now"], span: 1 },
  { capability: "portfolio.momentum", title: "Against the index", given: owned, show: "answer", draw: Strength, needs: SAVE, span: 1 },
  { capability: "sectors.ownership", title: "Who owns it", ...indian(single), show: ["headline", "facts"], span: 1 },
  { capability: "screens.vcp", title: "Narrowing before a breakout", given: list, show: ["headline"], span: 1 },
  { capability: "screens.momentum_burst", title: "Sudden strength", given: list, show: ["headline"], span: 1 },
  { capability: "research.filings", title: "Documents you saved", ...indian(many), show: "answer", span: 1 },
  { capability: "research.promises", title: "What the board promised", ...indian(single), show: "answer", span: 1 },
  { capability: "alerts.triggers", title: "Your triggers on it", given: single, show: "answer" },
];
