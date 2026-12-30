import { AtAGlance } from "./AtAGlance";
import { AboutLookAt, AboutRan, AboutWaiting, Brief, DayHead, LookAt, Moves, RanByItself, SectorRelief, Waiting, Worth } from "./DayParts";
import { SAVE } from "./PortfolioParts";
import type { Workspace } from "./types";

export const day: Workspace = {
  title: "Day",
  head: DayHead,
  lead: true,
  portfolio: true,
  panels: [
    { piece: SectorRelief, margin: AtAGlance },
    { capability: "market.morning_brief", title: "The brief", given: () => ({}), show: "headline", draw: Brief, span: 1 },
    {
      capability: "report.daily", title: "What you own", given: ({ portfolio }) => (portfolio ? {} : null), show: "facts", draw: Worth, needs: SAVE, first: SAVE, span: 1,
      about: "Changes compare the last two closes, corrected for splits. Dividends are not counted.",
    },
    { piece: LookAt, margin: AboutLookAt, span: 1 },
    { piece: Waiting, margin: AboutWaiting, span: 1 },
    { capability: "report.daily", title: "The largest moves", given: ({ portfolio }) => (portfolio ? {} : null), show: "table:Largest moves", draw: Moves, needs: SAVE, span: 1 },
    {
      capability: "risk.events", title: "Ahead for what you hold", given: ({ portfolio }) => (portfolio ? { portfolio } : null), show: "table:Events", needs: SAVE, span: 1,
      about: "A calendar can miss an event or a changed day. Nothing found is not proof that nothing comes.",
    },
    { capability: "macro.release_dates", title: "Ahead for the economy", given: () => ({}), show: ["table:Days you saved", "table:Expected, from the past"], only: ["Day", "Release", "Figure", "From", "To", "Country"], under: true },
    {
      capability: "news.monitor", title: "News on your shares", given: ({ held, market }) => (held.length && market === "IN" ? { symbols: held } : {}), show: "table:Events, the weightiest first",
      only: ["Share", "First told", "Headline", "Share moved"], most: 6, about: "Headlines are other people's words. No model was shown them.",
    },
    { capability: "market.regime_daily", title: "State of the market", given: () => ({}), show: ["headline", "facts"], only: ["Most in shares", "Market status", "Distribution days", "Zone of the top risk"], span: 1 },
    { capability: "practice.account", title: "Practice account", given: () => ({}), show: ["headline", "facts"], span: 1, first: { says: "", link: { text: "Open a practice account", to: "/app/c/practice.open" } } },
    { piece: RanByItself, margin: AboutRan },
  ],
};
