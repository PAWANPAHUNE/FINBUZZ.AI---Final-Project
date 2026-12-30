import { AGENT_CHECK, AGENT_READS, EXPLAINS_NAMES, KEPT_CLOSED, KEPT_PRIVATE, NOTHING_CHANGES, ROLES, addressOf, from, loopOf } from "./behind";
import type { FeatureGuide } from "./shape";

const CONTEXT = { goes: AGENT_READS, keptBack: [KEPT_CLOSED, KEPT_PRIVATE] };

export const market: FeatureGuide = {
  key: "market",
  question: "Is the whole market rising, or only a few big names?",
  forWhom: "Anyone who wants to know how healthy the market is before looking at single shares.",
  when: "Once a week, or on a day when the index and your shares go different ways.",
  give: [
    { what: "An index", example: "Nifty 50", typed: "NIFTY50", leftOut: "It takes the Nifty 500, which needs more time." },
    { what: "How many trading days to look back", example: "500", leftOut: "It looks back 500 trading days." },
  ],
  get: [
    "How many shares of the index stand above their average price of the last 200 days.",
    "A score of health from 0 to 100, with every part of it shown.",
    "A line of the past months with its turning points.",
    "One reading of all scores together, with the most that its rules would hold in shares.",
  ],
  helps: {
    decision: "Whether a weak day in your portfolio comes from your shares or from the whole market.",
    example: "66% of the Nifty 50 shares stand above their 200-day average; a month earlier it was 74%.",
    samples: ["market__market.breadth"],
  },
  steps: [
    "Open Research, then Health of the market.",
    "Keep the Nifty 50, or choose another index.",
    "Press “Count again”. The first time takes minutes, because every share is counted.",
    "Read the sentence, then the parts of the score.",
  ],
  next: [
    { key: "sectors", why: "See which parts of the market carry the rise.", opens: "sectors.rotation", brings: [{ what: "the index", into: "index" }] },
    { key: "find", why: "Look for shares in the same index by your own rules.", opens: "screens.filter", brings: [{ what: "the index", into: "index" }] },
  ],
  agent: {
    role: ROLES["market-intelligence"],
    effort: "normal",
    task: "Read the health of the Nifty 50 (NIFTY50) on the last trading day. Show how many shares stand above their long average, now and a month ago. Add the score for signs of a top. Name what was left out.",
    change: [{ word: "Nifty 50 (NIFTY50)", to: "another index" }],
    needs: ["market.breadth", "market.top_risk"],
    sees: "names",
    withFigures: "Read the health of the Nifty 50. Tell me which parts of the score are weak, and what changed within a month.",
  },
  behind: {
    services: [
      { id: "market.breadth", name: "Market breadth", does: "Counts how many shares of an index take part in its move." },
      { id: "market.regime_daily", name: "Daily market regime", does: "Collects eight scores into one reading, and compares it with the last." },
      { id: "market.uptrends", name: "Shares in an uptrend", does: "Counts the shares that rise by fixed rules, sector by sector." },
      { id: "market.top_risk", name: "Risk of a market top", does: "Goes through six signs that were seen before earlier tops." },
      { id: "risk.posture", name: "Market posture", does: "Turns scores that you type into an upper mark for shares." },
    ],
    address: addressOf("market.breadth"),
    sources: [
      from("yahoo", "Closing prices of the indices."),
      from("nse_files", "Daily prices of every member."),
      from("index_history", "Which shares the index held on each day."),
      from("nsdl", "What foreign funds bought and sold."),
      from("rbi_rates", "The Indian interest rate for ten years."),
    ],
    model: EXPLAINS_NAMES,
    loop: loopOf(ROLES["market-intelligence"]),
    context: CONTEXT,
    checks: [
      "Only shares that were in the index at that time are counted.",
      "A part without data is left out by name, and the others count for more.",
      AGENT_CHECK,
    ],
    yes: NOTHING_CHANGES,
  },
  limits: [
    "The method was made for the US market and is not adjusted to India: read the direction, not the exact score.",
    "The upper mark for shares comes from fixed rules. It is a reading, not advice for you.",
  ],
};

export const sectors: FeatureGuide = {
  key: "sectors",
  question: "Which parts of the market lead, and which fall behind?",
  forWhom: "Anyone who wants to see if their shares belong to a strong or a weak part of the market.",
  when: "Once a month, or when one of your shares lags and you want to know why.",
  give: [
    { what: "An index, to see how broad each rise is", example: "Nifty 50", typed: "NIFTY50", leftOut: "It takes the Nifty 500." },
    { what: "A theme of your own: a name and at least four shares", example: "None", leftOut: "It reads the ten ready themes." },
  ],
  get: [
    "The Nifty sectors in order of their last three months, each beside the Nifty 50.",
    "Ten themes, such as clean energy, with how hot and how far along each one is.",
    "What foreign funds bought and sold in Indian shares.",
  ],
  helps: {
    decision: "Whether a weak share has a problem of its own, or shares it with its whole sector.",
    example: "Over three months Nifty Pharma rose 17.0%, 8.61 points more than the Nifty 50, and Nifty Metal fell 12.2%.",
    samples: ["sectors__sectors.rotation"],
  },
  steps: [
    "Open Research, then Sectors.",
    "Leave everything as it is, or type a theme of your own.",
    "Press “Rank them again” and find the sector of your share.",
  ],
  next: [
    { key: "find", why: "Look for shares inside the sector you picked.", opens: "screens.filter", brings: [{ what: "the index of the sector", into: "index" }] },
    { key: "news", why: "Read what was told about the shares of a theme.", opens: "news.monitor", brings: [{ what: "the shares", into: "symbols" }] },
  ],
  agent: {
    role: ROLES["sector-intelligence"],
    effort: "normal",
    task: "Use the Nifty 50 (NIFTY50). Give the strongest and the weakest sector of three months, and the hottest theme. Add what foreign funds did in the last 21 days.",
    change: [{ word: "Nifty 50 (NIFTY50)", to: "another index" }],
    needs: ["sectors.rotation", "sectors.themes", "sectors.flows"],
    sees: "names",
    withFigures: "Compare the Nifty sectors over one, three and six months. Tell me where the order changed most, and how broad each rise is.",
  },
  behind: {
    services: [
      { id: "sectors.rotation", name: "Sector rotation", does: "Puts the sectors in order and counts their rising shares." },
      { id: "sectors.themes", name: "Market themes", does: "Measures how hot each theme is, from prices alone." },
      { id: "sectors.flows", name: "Foreign and Indian fund flows", does: "Reads the daily report on foreign funds." },
    ],
    address: addressOf("sectors.rotation"),
    sources: [
      from("yahoo", "Closing prices of the sector indices."),
      from("nse_files", "Daily prices of the shares in each sector and theme."),
      from("nsdl", "What foreign funds bought and sold."),
      from("index_history", "Which shares belong to each sector."),
    ],
    model: EXPLAINS_NAMES,
    loop: loopOf(ROLES["sector-intelligence"]),
    context: CONTEXT,
    checks: [
      "A sector without three months of prices is named and left out.",
      "Each table carries the day of its prices.",
      AGENT_CHECK,
    ],
    yes: NOTHING_CHANGES,
  },
  limits: [
    "Which sector leads in which part of a business cycle is a rule of thumb, not tested in India.",
    "What Indian funds buy is missing, because no free source allows the use of their figures.",
  ],
};

export const news: FeatureGuide = {
  key: "news",
  question: "What was said about my shares, and did it matter?",
  forWhom: "Anyone who does not want to read thirty headlines to find the five that count.",
  when: "In the evening, or at once when one of your shares makes a sudden move.",
  give: [
    { what: "The shares", example: "Titan", typed: "TITAN", leftOut: "It takes the shares of your trade ideas." },
    { what: "How many days to look back", example: "10", leftOut: "It looks back 10 days." },
    { what: "What the events mean for the time ahead, if you judge it", example: "A single event", leftOut: "It counts them as single events." },
  ],
  get: [
    "Reports of the same event put together, the weightiest first, each with its link.",
    "How the share moved on that day, and how many places told the story.",
    "How many headlines were good, bad, mixed or not clear.",
    "Results, dividends and meetings that are known to come.",
  ],
  helps: {
    decision: "Which one or two stories are worth reading to the end.",
    example: "For Titan, 32 reports of ten days became 29 events, and only 5 came on a day of a large move.",
    samples: ["news__news.monitor"],
  },
  steps: [
    "Open Research, then News.",
    "Type one or more shares.",
    "Press “Look again” and read the story under the picture.",
    "Follow the link before you rely on a headline.",
  ],
  next: [
    { key: "share", why: "See the accounts and the chart of the share behind the story.", opens: "research.company", brings: [{ what: "the share", into: "symbol" }] },
    { key: "evidence", why: "Look in the company's own documents for what the story claims.", opens: "research.find_in_filings", brings: [{ what: "the share", into: "symbols" }] },
    { key: "journal", why: "Write down why the story changes your plan.", opens: "journal.new_idea", brings: [{ what: "the share", into: "symbol" }] },
  ],
  agent: {
    role: ROLES["master-orchestrator"],
    effort: "normal",
    task: "Make one page on Titan (TITAN). Count the events of the last ten days, and the weighty ones among them. Add the next known date, the last close and its distance from the high of the year.",
    change: [{ word: "Titan (TITAN)", to: "your share" }],
    needs: ["news.monitor", "news.catalysts", "charts.look"],
    sees: "names",
    withFigures: null,
  },
  behind: {
    services: [
      { id: "news.monitor", name: "News on your shares", does: "Collects headlines, joins those of one event and weighs them." },
      { id: "news.catalysts", name: "What can move your shares", does: "Lists dated events ahead and recent ones behind." },
      { id: "news.calendar", name: "Company events ahead", does: "Shows results, dividends and meetings of your shares or an index." },
    ],
    address: addressOf("news.monitor"),
    sources: [
      from("nse_files", "What companies told the exchange, and the prices of the day."),
      from("google_news", "Headlines of many newspapers, with their links."),
      from("economic_times", "Headlines with their links."),
      from("mint", "Headlines with their links."),
      from("businessline", "Headlines with their links."),
      from("yahoo", "Headlines, and the closing prices of the index."),
    ],
    model: {
      works: "never",
      who: "None, not even when you ask for an explanation.",
      does: "A sentence of a model can turn a headline round, and code can't notice it. So you read the headlines as they were told.",
    },
    loop: loopOf(ROLES["master-orchestrator"]),
    context: { goes: AGENT_READS, keptBack: ["The headlines themselves. The terms of the newspapers do not let a model read them.", KEPT_CLOSED, KEPT_PRIVATE] },
    checks: [
      "A headline that does not name your company stands in a list of its own.",
      "A report after 15:30 is compared with the move of the next trading day.",
      AGENT_CHECK,
    ],
    yes: NOTHING_CHANGES,
  },
  limits: [
    "Fixed lists of words decide what is good or bad, so read the story before you rely on it.",
    "A name that others share lets strangers in: the example holds a Greek company that is also called Titan.",
  ],
};
