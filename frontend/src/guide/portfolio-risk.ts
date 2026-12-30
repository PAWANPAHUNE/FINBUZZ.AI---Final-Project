import {
  AGENT_CHECK, AGENT_READS, EXPLAINS_FIGURES, EXPLAINS_NAMES, KEPT_CLOSED, KEPT_PRIVATE, ROLES, addressOf, from, loopOf,
} from "./behind";
import type { FeatureGuide } from "./shape";

export const size: FeatureGuide = {
  key: "size",
  question: "How many shares fit, and what do I lose if I am wrong?",
  forWhom: "Anyone who is about to place an order and has only a feeling for how much.",
  when: "Before every order.",
  give: [
    { what: "The value of your whole account", example: "₹5,00,000", typed: "500000", leftOut: null },
    { what: "The price at which you would buy", example: "₹1,500", typed: "1500", leftOut: null },
    { what: "The price at which you would give up, called the stop", example: "₹1,425", typed: "1425", leftOut: "Then you give the usual daily move of the share instead." },
    { what: "The most you may lose, as a part of the account", example: "1%", leftOut: "It takes your saved limit, or 1% if you saved none." },
    { what: "The most in one share, as a part of the account", example: "25%", typed: "25", leftOut: "Your saved limit counts, if you have one." },
    { what: "What your broker charges", example: "Empty", leftOut: "Brokerage counts as zero, and the answer says so." },
  ],
  get: [
    "The number of shares, and which rule sets it: risk, cash or a limit.",
    "What you lose at the stop, with all charges.",
    "Every tax and charge of a trade, and the price that pays them back.",
    "A look at plan, stop, size and recent losses before you order.",
  ],
  helps: {
    decision: "How large a trade may be, so that being wrong stays small.",
    example: "With ₹5,00,000, a price of ₹1,500 and a stop at ₹1,425, at most 63 shares fit; the loss is ₹4,935.20.",
    samples: ["size__risk.position_size"],
  },
  steps: [
    "Open Portfolio, then Size and true cost.",
    "Type your account, the price and the stop.",
    "Read the number of shares and the loss at the stop.",
    "Open the bill to see every charge.",
  ],
  next: [
    { key: "practice", why: "Try the trade with virtual money first.", opens: "practice.order", brings: [{ what: "the number of shares", into: "quantity" }, { what: "the stop", into: "give_up" }] },
    { key: "journal", why: "Write the plan down before you order.", opens: "journal.new_idea", brings: [{ what: "the price", into: "planned_entry" }, { what: "the stop", into: "stop" }] },
  ],
  agent: {
    role: ROLES["risk-management"],
    effort: "normal",
    task: "My account holds ₹5,00,000. I look at a share at ₹1,500 and would give up at ₹1,425. Work out how many fit at 1% risk. Then give all charges if I sold them at ₹1,700.",
    change: [
      { word: "₹5,00,000", to: "the value of your account" }, { word: "₹1,500", to: "your price" },
      { word: "₹1,425", to: "your stop" }, { word: "₹1,700", to: "the price you hope for" },
    ],
    needs: ["risk.position_size", "risk.true_cost"],
    sees: "figures",
    withFigures: null,
  },
  behind: {
    services: [
      { id: "risk.position_size", name: "Position size", does: "Works out how many shares fit your risk, your cash and your limits." },
      { id: "risk.true_cost", name: "True cost of a trade", does: "Adds up every tax and charge of buying and selling." },
      { id: "risk.check_trade", name: "Check before a trade", does: "Looks at plan, stop, size, recent losses and your own rules." },
    ],
    address: addressOf("risk.position_size"),
    sources: [
      from("rulebook", "Taxes, charges and price limits, each with its first day."),
      from("you", "Your account, your limits and your journal."),
      from("yahoo", "The last price, for the check before a trade."),
    ],
    model: EXPLAINS_FIGURES,
    loop: loopOf(ROLES["risk-management"]),
    context: {
      goes: AGENT_READS,
      keptBack: ["The last price of the share, if the check before a trade looked it up.", KEPT_PRIVATE],
    },
    checks: [
      "Money is counted in exact decimals and never rounded on the way.",
      "The smallest of what risk, cash and limits allow is taken, rounded down to whole shares.",
      "A rate that nobody has checked at the official page is named.",
      AGENT_CHECK,
    ],
    yes: "Size and cost change nothing. An agent may not use the check before a trade: only you can.",
  },
  limits: [
    "Finbuzz sends no order. You place it yourself at your broker.",
    "Brokerage counts as zero until you type what your broker takes, and tax on a profit is not included.",
  ],
};

export const portfolio: FeatureGuide = {
  key: "portfolio",
  question: "How am I doing, and what could hurt me?",
  forWhom: "Anyone who owns several shares and knows each one, but not the whole.",
  when: "Once a month, and on days when the market falls hard.",
  give: [
    { what: "What you own, saved once: typed, or from a file of your broker", example: "Example, a made-up portfolio of 8 shares", typed: "Example", leftOut: null },
    { what: "Your own limits", example: "Empty", leftOut: "Usual marks are shown, such as at most 15% in one share." },
    { what: "A fall to try", example: "Banks fall by 30%", leftOut: "You can replay falls that really happened." },
  ],
  get: [
    "What everything is worth, by share and by sector.",
    "Which limits are kept, broken or not known.",
    "How much of the risk each share brings.",
    "Shares that move together, or belong to one business group.",
    "What a fall such as that of 2020 would have taken.",
  ],
  helps: {
    decision: "Which single thing to look at first: one share, one sector, or a fall you could not bear.",
    example: "In the example worth ₹3,53,047, a fall of all banks by 30% would take ₹32,591.40.",
    samples: ["portfolio__portfolio.health", "portfolio__portfolio.what_if"],
  },
  steps: [
    "Open Portfolio. Save what you own once, or look at the example.",
    "Read the value, then the limits that are broken.",
    "Try a fall, or a purchase, without changing anything.",
  ],
  next: [
    { key: "build", why: "See what it takes to come back inside a limit.", opens: "portfolio.build", brings: [{ what: "the portfolio", into: "portfolio" }, { what: "the broken limit", into: "limits" }] },
    { key: "options", why: "See what protecting the largest holding would cost.", opens: "options.protect", brings: [{ what: "the share", into: "symbol" }, { what: "how many you own", into: "shares" }] },
    { key: "news", why: "Read what was told about the shares you own.", opens: "news.monitor", brings: [{ what: "the shares", into: "symbols" }] },
  ],
  agent: {
    role: ROLES["risk-management"],
    effort: "normal",
    task: "Go through my saved portfolio Example. Give its largest holding, its five largest together, and what the fall of 2020 would have taken. Add how many days a full sale needs. Say what you could not find out.",
    change: [{ word: "Example", to: "the name of your portfolio" }],
    needs: ["risk.exposure", "risk.crisis_replay", "risk.days_to_exit"],
    sees: "names",
    withFigures: "Go through what I own and tell me the three things that could hurt me most.",
  },
  behind: {
    services: [
      { id: "portfolio.save", name: "Save a portfolio", does: "Keeps what you own as a new version, after your yes." },
      { id: "portfolio.health", name: "Health of a portfolio", does: "Works out value, sectors, limits and risk." },
      { id: "portfolio.hidden", name: "Hidden concentration", does: "Finds shares that move together or belong to one business group." },
      { id: "risk.exposure", name: "Exposure and concentration", does: "Compares what you own with your saved risk limits." },
      { id: "risk.crisis_replay", name: "Crisis replay", does: "Lets a fall of the past happen to what you own today." },
      { id: "portfolio.what_if", name: "What if", does: "Tries a purchase, a sale or a fall. Nothing is changed." },
    ],
    address: addressOf("portfolio.health"),
    sources: [
      from("you", "What you own, and your limits."),
      from("nse_files", "The last prices, and a year of daily moves."),
      from("yahoo", "Prices of the index and of falls long ago."),
      from("index_history", "Which sector lists hold each share."),
    ],
    model: EXPLAINS_NAMES,
    loop: loopOf(ROLES["risk-management"]),
    context: {
      goes: AGENT_READS,
      keptBack: ["The value and the parts of your portfolio, because they rest on prices that no model may read.", KEPT_CLOSED, KEPT_PRIVATE],
    },
    checks: [
      "A limit that could not be tested is called not verified, never kept.",
      "Each figure says how it was worked out, and from which day its price is.",
      "The database itself keeps each person's holdings apart.",
      AGENT_CHECK,
    ],
    yes: "Saving a portfolio waits for your yes. An agent may read it, but can't save or change it.",
  },
  limits: [
    "The next fall will look different from the last one, and a replay counts no dividends.",
    "Usual marks come from general practice. Nobody checked that they fit you, so set your own.",
  ],
};
