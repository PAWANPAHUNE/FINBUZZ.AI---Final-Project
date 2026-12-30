import { AGENT_CHECK, AGENT_READS, EXPLAINS_NAMES, KEPT_CLOSED, KEPT_PRIVATE, NOTHING_CHANGES, ROLES, addressOf, from, loopOf } from "./behind";
import type { FeatureGuide } from "./shape";

export const day: FeatureGuide = {
  key: "day",
  question: "What happened, and what should I look at today?",
  forWhom: "Anyone who owns shares and has only a few minutes before the market opens.",
  when: "In the morning before the market opens, and once more in the evening after it has closed.",
  give: [
    { what: "The shares you follow", example: "None typed", leftOut: "It takes the shares of your trade ideas." },
    { what: "Your saved portfolio, for the dates ahead", example: "Example", leftOut: "You can type shares instead." },
    { what: "What your broker shows for GIFT Nifty this morning", example: "Empty", leftOut: "The page says that this sign is missing." },
  ],
  get: [
    "How the markets of India and the world ended, each with its day and its source.",
    "What changed since your last brief.",
    "The news of the night on your shares, each with its link.",
    "Results, dividends and meetings ahead, as far as the calendar reaches.",
    "In the evening, the winners and losers of the day, the sectors and the fund flows.",
  ],
  helps: {
    decision: "Whether something you own needs you today, or whether you can close the page.",
    example: "The Nifty 50 closed at 25,280.4, down 0.96%, and 42 of its 50 shares fell: the whole market was weak.",
    samples: ["day__market.board", "day__market.closing_review"],
  },
  steps: [
    "Open Today.",
    "Press the morning brief. Every field may stay empty.",
    "Read what changed, then the dates ahead of your shares.",
    "After the close, press the closing review.",
  ],
  next: [
    { key: "portfolio", why: "See what the day did to your own money.", opens: "portfolio.health", brings: [{ what: "the name of your portfolio", into: "portfolio" }] },
    { key: "news", why: "Read everything about one share that is named in the brief.", opens: "news.monitor", brings: [{ what: "the share", into: "symbols" }] },
    { key: "market", why: "See if the whole market moved or only a few names.", opens: "market.breadth", brings: [{ what: "the index", into: "index" }] },
  ],
  agent: {
    role: ROLES["master-orchestrator"],
    effort: "normal",
    task: "Make my page for this morning from the saved portfolio Example. Give the signs of the night, the value of what I own, how many limits are broken and the next event. Say what is missing or old.",
    change: [{ word: "Example", to: "the name of your portfolio" }],
    needs: ["market.board", "portfolio.health", "risk.events"],
    sees: "names",
    withFigures: "Read this morning's figures and my portfolio Example. Tell me in five sentences what changed and what it did to my money.",
  },
  behind: {
    services: [
      { id: "market.morning_brief", name: "Morning brief", does: "Says what changed since the last brief, and adds the news of the night." },
      { id: "market.board", name: "Before-the-bell board", does: "Lists how world markets, oil, gold and the rupee ended." },
      { id: "risk.events", name: "Events ahead", does: "Looks for results, dividends and meetings of your shares." },
      { id: "market.closing_review", name: "Closing review", does: "Sums up the day: indices, sectors, fund flows and news." },
    ],
    address: addressOf("market.morning_brief"),
    sources: [
      from("yahoo", "Closing prices of the markets of India and the world."),
      from("nse_files", "Company events and the positions of large traders."),
      from("nsdl", "What foreign funds bought and sold."),
      from("treasury", "The American interest rate for ten years."),
      from("rbi_rates", "The Indian interest rate for ten years."),
      from("frankfurter", "The rupee against the dollar."),
      from("google_news", "Headlines with their links."),
      from("economic_times", "Headlines with their links."),
      from("mint", "Headlines with their links."),
      from("index_history", "Which shares an index holds."),
      from("you", "Your trade ideas and your saved portfolio."),
    ],
    model: EXPLAINS_NAMES,
    loop: loopOf(ROLES["master-orchestrator"]),
    context: { goes: AGENT_READS, keptBack: [KEPT_CLOSED, KEPT_PRIVATE] },
    checks: [
      "Code writes every sentence of the brief, and each figure points to its saved value.",
      "A value that is old or missing stands in a list of its own.",
      AGENT_CHECK,
    ],
    yes: NOTHING_CHANGES,
  },
  limits: [
    "It says what happened, not how the market will open.",
    "No free source here has GIFT Nifty, so you type it in.",
  ],
};
