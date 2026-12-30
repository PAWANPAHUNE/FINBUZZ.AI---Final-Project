import {
  AGENT_CHECK, AGENT_READS, EXPLAINS_FIGURES, EXPLAINS_NAMES, KEPT_CLOSED, KEPT_PRIVATE, ROLES, addressOf, from, loopOf,
} from "./behind";
import type { FeatureGuide } from "./shape";

const CONTEXT = { goes: AGENT_READS, keptBack: [KEPT_CLOSED, KEPT_PRIVATE] };

export const test: FeatureGuide = {
  key: "test",
  question: "Would my rules have worked in the past?",
  forWhom: "Anyone who follows a rule, or heard of one, and wants to see it lose before it costs money.",
  when: "Before you follow a rule with real money.",
  give: [
    { what: "The rules, in your words or saved earlier", example: "Own Nifty 50 shares above their average of 200 days, at most ten at a time", typed: "Above the 200-day average", leftOut: null },
    { what: "The first and the last day", example: "1 January 2018 to 29 December 2023", typed: "2018-01-01, 2023-12-29", leftOut: null },
    { what: "The money at the beginning", example: "₹10,00,000", typed: "1000000", leftOut: "It takes ₹10,00,000." },
  ],
  get: [
    "What the money became, beside the index.",
    "The worst fall on the way, and how long it lasted.",
    "Every trade with its charges, and every order that could not be filled.",
    "What makes the test doubtful, such as a company that is missing.",
  ],
  helps: {
    decision: "Whether a rule is worth your time, or whether owning the index would have done as well.",
    example: "₹10,00,000 became ₹16,14,458, which is 10.51% a year; the Nifty 50 itself made 11.35%.",
    samples: ["test__backtest.run"],
  },
  steps: [
    "Open Lab, then Test a strategy.",
    "Keep the example rules, or say your own idea in words and confirm the rules.",
    "Press start and wait a few minutes.",
    "Read what speaks against the test before you look at the gain.",
  ],
  next: [
    { key: "practice", why: "Follow the rules by hand with virtual money.", opens: "practice.open", brings: [{ what: "the money at the beginning", into: "cash" }] },
    { key: "journal", why: "Write down what you learned, also when the rule failed.", opens: "journal.new_idea", brings: [{ what: "the rules in words", into: "statement" }] },
  ],
  agent: {
    role: ROLES["backtesting"],
    effort: "normal",
    task: "Test my saved strategy “Above the 200-day average” from 1 January 2018 to 29 December 2023 with ₹10,00,000. Give the money at the end, the worst fall and the index beside it. Then check if it was more than luck.",
    change: [
      { word: "“Above the 200-day average”", to: "the name of your strategy" },
      { word: "1 January 2018 to 29 December 2023", to: "your days" },
    ],
    needs: ["backtest.run", "backtest.robust"],
    sees: "names",
    withFigures: "Test my strategy “Above the 200-day average”, then try to break it. Tell me the strongest reason not to trust it.",
  },
  behind: {
    services: [
      { id: "strategy.from_words", name: "Strategy from words", does: "A model turns your idea into rules, and lists what you did not say." },
      { id: "strategy.save", name: "Save a strategy", does: "Keeps the rules under a name, with every older version." },
      { id: "backtest.run", name: "Backtest a strategy", does: "Plays the rules day by day on past prices, after charges." },
      { id: "backtest.robust", name: "Is it more than luck?", does: "Tries other numbers, twice the costs and other first days." },
    ],
    address: addressOf("backtest.run"),
    sources: [
      from("nse_files", "The real price of each share on each day."),
      from("nse_old_days", "Prices of companies that left the exchange, once they were fetched."),
      from("yahoo", "Splits and dividends, and prices to compare with."),
      from("index_history", "Which shares the index held on each day."),
      from("rulebook", "The charges of each day."),
    ],
    model: {
      works: "in one part",
      who: "GPT-OSS 120B on Groq's free plan, then Qwen on Groq, then Claude.",
      does: "It turns an idea in words into rules, which you confirm. The test itself is code.",
    },
    loop: loopOf(ROLES["backtesting"]),
    context: { goes: ["For an idea in words: only what you wrote.", ...AGENT_READS], keptBack: [KEPT_CLOSED, KEPT_PRIVATE] },
    checks: [
      "The rules are asked again with later prices cut off, and must answer the same.",
      "The last fifth of the time is held back for one later test.",
      "Every try of a strategy is counted, because many tries make luck likely.",
      "When a daily price leaves a doubt, it counts against the trader.",
    ],
    yes: "Testing changes nothing. When you save a strategy and something looks like a slip, Finbuzz asks you first.",
  },
  limits: [
    "What worked in the past need not work again.",
    "In the example one company is missing, and the answer itself says not to rely on it.",
  ],
};

export const practice: FeatureGuide = {
  key: "practice",
  question: "Can I try it without real money?",
  forWhom: "Anyone who has never placed an order, or wants to try a new way first.",
  when: "Before your first order, or for a few evenings with a week of the past that was wild.",
  give: [
    { what: "A name for the account and its virtual money", example: "Election 3, with ₹5,00,000", typed: "Election 3, 500000", leftOut: "The money is needed. A replay may go without a name." },
    { what: "A day of the past to begin with", example: "3 June 2024, the days of the election", typed: "2024-06-03", leftOut: "It begins today, or chance picks a time and hides it." },
    { what: "An order: the share, how many, and where you would give up", example: "100 shares of State Bank of India", typed: "SBIN, buy, 100", leftOut: "You can also look on without an order." },
    { what: "Why you want it", example: "Fell with the market", leftOut: "The review shows that no reason was written." },
  ],
  get: [
    "The market of that evening, and nothing of what came later.",
    "Your money, your shares and their value on each day.",
    "Every order with what became of it, and every charge.",
    "A review beside the index, and beside doing nothing more.",
  ],
  helps: {
    decision: "Whether you can keep to your own plan when prices move.",
    example: "In five market days of June 2024 the account made 1.02% while the index lost 0.02%, after ₹92.53 of charges.",
    samples: ["practice__practice.review"],
  },
  steps: [
    "Open Lab, then Practice.",
    "Open an account and choose a day of the past.",
    "Place an order and press for the next day.",
    "After some days, open the review.",
  ],
  next: [
    { key: "journal", why: "Keep the idea and what you learned from it.", opens: "journal.new_idea", brings: [{ what: "the share", into: "symbol" }, { what: "the reason", into: "statement" }] },
    { key: "test", why: "Say your way as a rule and test it on many years.", opens: "strategy.from_words", brings: [{ what: "the reason you wrote", into: "words" }] },
  ],
  agent: {
    role: ROLES["trade-execution"],
    effort: "normal",
    task: "Go through my practice account Election 3. Give the result beside the index, all charges, and how many orders the check refused. Place no order.",
    change: [{ word: "Election 3", to: "the name of your account" }],
    needs: ["practice.review", "practice.account"],
    sees: "names",
    withFigures: "Go through my practice account Election 3. Tell me where I did not keep to my own plan.",
  },
  behind: {
    services: [
      { id: "practice.open", name: "Open a practice account", does: "Makes an account with virtual money." },
      { id: "practice.look", name: "Look at the market of a practice account", does: "Shows the market as it was known on that evening." },
      { id: "practice.order", name: "Place a practice order", does: "Checks a purchase, then keeps it for the next market day." },
      { id: "practice.ticket", name: "Order with a condition", does: "Watches a condition and asks you when it holds." },
      { id: "practice.next_day", name: "Next day of a replay", does: "Plays the next market day and fills waiting orders." },
      { id: "practice.catch_up", name: "Bring the practice account up to date", does: "Works every market day since the last time." },
      { id: "practice.account", name: "Practice account", does: "Shows money, shares and orders." },
      { id: "practice.review", name: "Review of a practice account", does: "Sets your result beside the index, trade by trade." },
    ],
    address: addressOf("practice.open"),
    sources: [
      from("yahoo", "Prices, splits and dividends of the past."),
      from("nse_files", "Prices of the day."),
      from("index_history", "Which shares the index held on that evening."),
      from("rulebook", "Charges, price limits, and when money of a sale arrives."),
      from("you", "Your account, your orders and your reasons."),
    ],
    model: EXPLAINS_NAMES,
    loop: loopOf(ROLES["trade-execution"]),
    context: CONTEXT,
    checks: [
      "On days of the past every price ends with that evening.",
      "A purchase goes through the same checks as a real plan: size, stop and your limits.",
      "One order gets at most 5% of the shares that were traded that day.",
      AGENT_CHECK,
    ],
    yes: "A purchase that needs another look waits for your yes. An agent can look, but it can't place an order.",
  },
  limits: [
    "Virtual money only: no order ever goes to a broker.",
    "Virtual losses do not hurt, so it says little about how you act with real money.",
  ],
};

export const journal: FeatureGuide = {
  key: "journal",
  question: "What did I plan, what happened, and what do I learn from it?",
  forWhom: "Anyone who remembers the winners better than the losers.",
  when: "Before a trade, for the plan. After it, for the lesson. Once a month, for the sum.",
  give: [
    { what: "The share and why it should work", example: "Infosys: breaks out of a four-month base on high volume", typed: "INFY", leftOut: null },
    { what: "Your price, the price at which you give up, and your aim", example: "₹1,500, ₹1,425 and ₹1,700", typed: "1500, 1425, 1700", leftOut: "The idea is kept without a plan, and size cannot be judged." },
    { what: "What would prove you wrong", example: "Empty", leftOut: "You can add it later." },
    { what: "For a look at your habits: the trade file of your broker", example: "Two example trades in Infosys", leftOut: "Only the trades of the journal are counted." },
  ],
  get: [
    "Each idea with everything that happened to it, day by day.",
    "The result, how long it took, and the best and worst price on the way.",
    "How many trades won, and the average result, by type of trade.",
    "What you did after a loss, and which of your limits you broke.",
  ],
  helps: {
    decision: "Which kind of trade to stop, and which habit costs you money.",
    example: "3 of 5 finished trades made money, with an average win of ₹8,650.50 and an average loss of ₹5,095.",
    samples: ["journal__journal.results"],
  },
  steps: [
    "Open Lab, then Journal.",
    "Write an idea with its price, its stop and its aim.",
    "When the trade is over, look back at it.",
    "Once a month, open the results by type.",
  ],
  next: [
    { key: "size", why: "Work out how many shares fit the plan you wrote.", opens: "risk.position_size", brings: [{ what: "your price", into: "entry" }, { what: "the stop", into: "stop" }] },
    { key: "test", why: "Test the kind of trade you make most on many years.", opens: "strategy.from_words", brings: [{ what: "why the trade should work", into: "words" }] },
  ],
  agent: {
    role: ROLES["performance-coach"],
    effort: "normal",
    task: "Look at the finished trades in my journal. Give how many won, the average win and the average loss, and the result by type of trade. Say if there are enough trades to learn from.",
    change: [],
    needs: ["journal.results"],
    sees: "figures",
    withFigures: null,
  },
  behind: {
    services: [
      { id: "journal.new_idea", name: "New trade idea", does: "Keeps your reason, your prices and what would prove you wrong." },
      { id: "journal.look_back", name: "Look back at a trade", does: "Lays the prices of those days beside your plan." },
      { id: "journal.results", name: "Results of your trades", does: "Counts finished trades by type, after charges." },
      { id: "risk.trade_coach", name: "Trading habits check", does: "Reads your broker's trades and looks for costly habits." },
    ],
    address: addressOf("journal.new_idea"),
    sources: [
      from("you", "Your ideas, your trades and your notes."),
      from("yahoo", "The best and the worst price while you held a share."),
    ],
    model: EXPLAINS_FIGURES,
    loop: loopOf(ROLES["performance-coach"]),
    context: { goes: AGENT_READS, keptBack: ["Prices that were looked up for a finished trade.", KEPT_PRIVATE] },
    checks: [
      "A win is a finished trade with a result above zero after charges.",
      "With few trades the answer says that they prove nothing about your skill.",
      AGENT_CHECK,
    ],
    yes: "What you type is saved when you press. When an agent wants to write a lesson, it waits for your yes.",
  },
  limits: [
    "It counts what you did. It never tells you what to trade.",
    "Files of brokers were tried with made-up samples, not yet with a real person's statement.",
  ],
};
