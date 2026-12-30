import {
  AGENT_CHECK, AGENT_READS, EXPLAINS_FIGURES, EXPLAINS_NAMES, KEPT_CLOSED, KEPT_PRIVATE, NOTHING_CHANGES, ROLES, addressOf, from, loopOf,
} from "./behind";
import type { FeatureGuide } from "./shape";

const CONTEXT = { goes: AGENT_READS, keptBack: [KEPT_CLOSED, KEPT_PRIVATE] };

export const build: FeatureGuide = {
  key: "build",
  question: "What would it take to bring my money back inside my limits?",
  forWhom: "Anyone whose portfolio has drifted, or who has new money to place by a plan.",
  when: "When a limit is broken, when new money arrives, or once a year.",
  give: [
    { what: "A saved portfolio", example: "Example, a made-up portfolio of 8 shares", typed: "Example", leftOut: "You can start from new money alone." },
    { what: "Your limits, in your own words or as figures", example: "No more than 20% in banks", leftOut: "The limits saved with the portfolio count." },
    { what: "Other shares that may be bought", example: "ITC and Sun Pharma", typed: "ITC\nSUNPHARMA", leftOut: "Only shares that you own already are used." },
    { what: "New money", example: "₹0", typed: "0", leftOut: "The plan moves only the money that is there." },
  ],
  get: [
    "A plan in whole shares, with the charges of every order.",
    "Two real alternatives beside it.",
    "Each limit tested again, after rounding and charges.",
    "The case against the plan, written by a second model.",
    "For a monthly sum: what to add each time, without selling anything.",
  ],
  helps: {
    decision: "Whether keeping a limit is worth the orders and the charges it needs.",
    example: "Five orders worth ₹72,411.80 bring banks in the example to 20% of the money, for charges of ₹88.14.",
    samples: ["build__portfolio.build"],
  },
  steps: [
    "Open Portfolio, then Build and rebalance.",
    "Write a limit in your own words, and confirm what Finbuzz understood.",
    "Press start and compare the plan with its two alternatives.",
    "Read the case against it before you do anything.",
  ],
  next: [
    { key: "size", why: "See the full bill of one order of the plan.", opens: "risk.true_cost", brings: [{ what: "the price", into: "price" }, { what: "the number of shares", into: "quantity" }] },
    { key: "practice", why: "Play an order of the plan with virtual money.", opens: "practice.order", brings: [{ what: "the share", into: "symbol" }, { what: "the number of shares", into: "quantity" }] },
    { key: "portfolio", why: "Let a fall happen to the portfolio as the plan would leave it.", opens: "portfolio.what_if", brings: [{ what: "the portfolio", into: "portfolio" }, { what: "the orders of the plan", into: "changes" }] },
  ],
  agent: {
    role: ROLES["portfolio-construction"],
    effort: "normal",
    task: "Build a plan for my saved portfolio Example with at most 20% in banks. ITC and Sun Pharma (SUNPHARMA) may be added. Give the number of orders, the money moved, all charges and the cash left.",
    change: [
      { word: "Example", to: "the name of your portfolio" }, { word: "at most 20% in banks", to: "your limits" },
      { word: "ITC and Sun Pharma (SUNPHARMA)", to: "shares that may be added" },
    ],
    needs: ["portfolio.build"],
    sees: "names",
    withFigures: "Build a plan for my portfolio Example with at most 20% in banks. Explain what the limit costs me, and what speaks against the plan.",
  },
  behind: {
    services: [
      { id: "portfolio.read_limits", name: "From words to limits", does: "A model reads your sentence, and you confirm each limit." },
      { id: "portfolio.build", name: "Build a portfolio to your limits", does: "Looks for whole shares that keep every limit." },
      { id: "portfolio.rebalance", name: "Drift and rebalancing", does: "Brings a portfolio back to the targets you set." },
      { id: "portfolio.contribute", name: "Monthly investment", does: "Shares out a monthly sum, so that your targets come nearer." },
    ],
    address: addressOf("portfolio.build"),
    sources: [
      from("you", "What you own, your limits and your words."),
      from("yahoo", "The last prices, and those of falls long ago."),
      from("nse_files", "The name and the industry of each share."),
      from("index_history", "Which sector lists hold each share."),
      from("rulebook", "Taxes and charges of each order."),
    ],
    model: {
      works: "in one part",
      who: "Words into limits: GPT-OSS 120B, then Qwen, then Claude. The case against the plan: Claude, and nobody in its place.",
      does: "The plan itself is worked out by code. The second model sees only how it was made: no name, no number.",
    },
    loop: loopOf(ROLES["portfolio-construction"]),
    context: {
      goes: ["For your limits: only the words you wrote.", ...AGENT_READS],
      keptBack: ["Every figure and every share of the plan, from the model that argues against it.", KEPT_CLOSED, KEPT_PRIVATE],
    },
    checks: [
      "A limit counts only if the model can quote the words you wrote for it.",
      "The plan is tested again in exact decimals, after rounding and charges.",
      "Objections come without numbers: code takes out every digit.",
      AGENT_CHECK,
    ],
    yes: "You confirm the limits before a plan is made. Nothing is ordered, and saving a plan is a step of its own.",
  },
  limits: [
    "A plan is a proposal. Tax on the sales is not counted.",
    "Only the limits you give count: in the example one share grows to 17.50% of the money.",
  ],
};

export const options: FeatureGuide = {
  key: "options",
  question: "What is the most I can lose, and what does protection cost?",
  forWhom: "Anyone who wants to keep shares but not the whole risk, or who was offered an option trade.",
  when: "Before a day that can move a share strongly, such as its results.",
  give: [
    { what: "The share, and how many you own", example: "Infosys, 800 shares", typed: "INFY, 800", leftOut: null },
    { what: "The last day of the options", example: "26 January 2027", typed: "2027-01-26", leftOut: null },
    { what: "The price below which you want to be protected, and its cost", example: "₹1,420, for ₹22 a share", typed: "1420, 22", leftOut: "It takes the price nearest to 5% below, from the exchange's saved file." },
    { what: "The price above which you would give up the gain, and what you get for it", example: "₹1,580, for ₹25 a share", typed: "1580, 25", leftOut: "It takes the price nearest to 5% above, from the same file." },
  ],
  get: [
    "The most you can lose and gain, and the price at which you come out even.",
    "A line of the result at every price on the last day.",
    "Three ways to protect a share, beside doing nothing.",
    "For options that end soon: what a small move does on the last day.",
  ],
  helps: {
    decision: "Whether sleeping well is worth its price, before you pay it.",
    example: "For 800 shares worth ₹12,00,000, protection below ₹1,420 costs ₹17,600 and holds the loss at ₹81,600.",
    samples: ["options__options.protect"],
  },
  steps: [
    "Open Portfolio, then Options and protection.",
    "Keep the example, or type your share and how many you own.",
    "Read the worst case of each way first.",
    "Compare the result at other prices in the list below.",
  ],
  next: [
    { key: "portfolio", why: "See how much of your whole money this share is.", opens: "portfolio.health", brings: [{ what: "your portfolio", into: "portfolio" }] },
    { key: "journal", why: "Write down why you protect it, and until when.", opens: "journal.new_idea", brings: [{ what: "the share", into: "symbol" }] },
  ],
  agent: {
    role: ROLES["master-orchestrator"],
    effort: "normal",
    task: "I own 800 Infosys shares (INFY) at a price of ₹1,500, lot 400. Compare a put at ₹1,420 for ₹22, a call at ₹1,580 for ₹25, and both together, until 26 January 2027. Give the cost and the most I can lose or gain.",
    change: [
      { word: "800 Infosys shares (INFY)", to: "your shares" }, { word: "₹1,500", to: "today's price" },
      { word: "26 January 2027", to: "the last day" },
    ],
    needs: ["options.protect"],
    sees: "figures",
    withFigures: null,
  },
  behind: {
    services: [
      { id: "options.strategy", name: "Option strategy", does: "Works out gain, loss and chance of any combination." },
      { id: "options.protect", name: "Protect my shares", does: "Compares three ways of protection with doing nothing." },
      { id: "options.expiry", name: "Expiry-day risk", does: "Shows what small moves do shortly before the end." },
    ],
    address: addressOf("options.protect"),
    sources: [
      from("you", "Your shares, and the prices you typed."),
      from("nse_files", "Prices of all options after the close, if you typed none."),
      from("yahoo", "The last price of the share or index, if you typed none."),
      from("rulebook", "Taxes and charges on options and futures."),
    ],
    model: EXPLAINS_FIGURES,
    loop: loopOf(ROLES["master-orchestrator"]),
    context: { goes: AGENT_READS, keptBack: ["Prices that were looked up and not typed by you.", KEPT_CLOSED, KEPT_PRIVATE] },
    checks: [
      "The worst case of a bare share is a price of zero, and it is shown as that.",
      "Worth before the last day comes from a published formula, and the answer names it.",
      "Rates that nobody has checked at the official page are named.",
      AGENT_CHECK,
    ],
    yes: NOTHING_CHANGES,
  },
  limits: [
    "The money your broker wants as a deposit for sold options is not counted.",
    "Real prices differ from the formula, most of all far from today's price.",
  ],
};

export const goals: FeatureGuide = {
  key: "goals",
  question: "What must I put in each month to get there?",
  forWhom: "Anyone who saves for a house, for education or for the time after work.",
  when: "Once a year, when your pay changes, or when a new wish has a price.",
  give: [
    { what: "Each goal: its cost today, the years left and what is saved", example: "House deposit: ₹25,00,000 in 6 years, ₹4,00,000 saved", typed: "House deposit, 25,00,000, 6, 4,00,000", leftOut: null },
    { what: "What you can put in each month", example: "₹40,000", typed: "40000", leftOut: "You learn what is needed, not whether your sum is enough." },
    { what: "How sure you want to be", example: "In 80 of 100 futures", typed: "80", leftOut: "It takes 80 of 100." },
    { what: "Growth and the rise of prices in a year", example: "9% and 6%", leftOut: "These two cautious round figures are taken." },
  ],
  get: [
    "The monthly sum that is enough in as many futures as you ask for.",
    "What each goal will cost by then.",
    "The first age at which you could stop working.",
    "How much of two funds lies in the same shares, and what a fund really gave.",
  ],
  helps: {
    decision: "How much to set aside each month, and which wish comes first.",
    example: "For a house deposit and education, ₹34,675 a month is enough for each goal in 80 of 100 futures.",
    samples: ["goals__goals.plan"],
  },
  steps: [
    "Open Portfolio, then Goals.",
    "Type your goals, the most important one first.",
    "Read the monthly sum and compare it with yours.",
    "Change a year or a cost, and look again.",
  ],
  next: [
    { key: "build", why: "Share out the monthly sum over what you own.", opens: "portfolio.contribute", brings: [{ what: "the monthly sum", into: "amount" }] },
    { key: "tax", why: "Compare a deposit, a bond and a debt fund for the part you must not lose.", opens: "income.compare", brings: [{ what: "the money saved so far", into: "amount" }] },
  ],
  agent: {
    role: ROLES["master-orchestrator"],
    effort: "normal",
    task: "I want ₹25,00,000 of today's money for a house deposit in 6 years, and ₹4,00,000 is saved. Find the monthly sum that is enough in 80 of 100 futures. Show it again for 90 of 100, and say what you assumed.",
    change: [
      { word: "₹25,00,000", to: "the cost today" }, { word: "house deposit in 6 years", to: "your goal and its year" },
      { word: "₹4,00,000", to: "what you have saved" },
    ],
    needs: ["goals.plan"],
    sees: "figures",
    withFigures: null,
  },
  behind: {
    services: [
      { id: "goals.plan", name: "Goal planner", does: "Finds the monthly sum for one goal or several." },
      { id: "goals.retire", name: "Retirement plan", does: "Finds how long your money lasts, and the first age that works." },
      { id: "sums.sip", name: "Monthly investment (SIP)", does: "Shows what a monthly sum becomes at a growth you choose." },
      { id: "funds.overlap", name: "Do your funds hold the same shares?", does: "Compares the share lists of two funds." },
      { id: "funds.returns", name: "What a fund really gave", does: "Works out the return of a fund, the worst year included." },
    ],
    address: addressOf("goals.plan"),
    sources: [
      from("you", "Your goals, and the growth you assume."),
      from("amfi", "The daily value of every Indian fund."),
      from("yahoo", "The index beside a fund."),
      from("rulebook", "How each kind of fund is taxed."),
    ],
    model: EXPLAINS_FIGURES,
    loop: loopOf(ROLES["master-orchestrator"]),
    context: { goes: AGENT_READS, keptBack: ["The daily values of funds. Your goals themselves may be read.", KEPT_PRIVATE] },
    checks: [
      "It tries 4,000 futures with good and bad years, not one straight line.",
      "The cost of each goal rises with prices until its year.",
      "Every assumption stands beside the answer, and you can change it.",
      AGENT_CHECK,
    ],
    yes: NOTHING_CHANGES,
  },
  limits: [
    "These are tried-out futures and no forecast; real falls can be deeper.",
    "Growth of 9% a year is an assumption. Nobody promises it.",
  ],
};

export const tax: FeatureGuide = {
  key: "tax",
  question: "What is left after tax?",
  forWhom: "Anyone who lives in India and sold shares or funds in this financial year.",
  when: "Before the financial year ends on 31 March, and when you prepare your return.",
  give: [
    { what: "Your trades, from a file of your broker or as text", example: "Infosys: 100 bought in June 2023, 60 sold in August 2025. TCS: 10 bought in May 2025, sold in September", typed: "INFY,2023-06-01,buy,100,1300", leftOut: null },
    { what: "The financial year", example: "2025-26", leftOut: "It takes the year that runs now." },
    { what: "Whether you live in India for tax", example: "Yes", leftOut: "The answer says: if you lived in India. Other rules hold abroad." },
    { what: "Your highest tax rate, old losses and dividends", example: "Empty", leftOut: "The highest rate counts, no old loss, and the dividends that the price data knows." },
  ],
  get: [
    "Each sale matched with its purchase, with the gain and how long you held it.",
    "Losses set against gains, and what is carried into later years.",
    "The tax in all, with every rule and the day from which it holds.",
    "A deposit, a bond and a debt fund side by side after tax.",
  ],
  helps: {
    decision: "Whether a sale before or after 31 March makes a difference for you.",
    example: "A long-term gain of ₹12,000 and a short-term loss of ₹4,000 leave about ₹0 of tax for 2025-26.",
    samples: ["tax__tax.india"],
  },
  steps: [
    "Open Portfolio, then Tax.",
    "Bring your broker's file, or keep the example trades.",
    "Press start and read the bill from top to bottom.",
    "Open the list of rules to see their dates.",
  ],
  next: [
    { key: "goals", why: "Put what is left toward a goal.", opens: "goals.retire", brings: [{ what: "the money that is left", into: "saved" }] },
    { key: "build", why: "Place what is left inside your limits.", opens: "portfolio.contribute", brings: [{ what: "the money that is left", into: "amount" }] },
  ],
  agent: {
    role: ROLES["master-orchestrator"],
    effort: "normal",
    task: "I live in India. I bought 100 Infosys (INFY) on 1 June 2023 at ₹1,300, and sold 60 on 1 August 2025 at ₹1,500. Work out my tax for 2025-26, with the gains and the free amount used.",
    change: [
      { word: "I bought 100 Infosys (INFY) on 1 June 2023 at ₹1,300, and sold 60 on 1 August 2025 at ₹1,500", to: "your trades" },
      { word: "2025-26", to: "your financial year" },
    ],
    needs: ["tax.india"],
    sees: "names",
    withFigures: null,
  },
  behind: {
    services: [
      { id: "tax.india", name: "Indian tax on gains and dividends", does: "Works out gains, losses and tax, sale by sale." },
      { id: "income.compare", name: "Deposit, bond or debt fund after tax", does: "Compares what three safe-looking choices leave." },
    ],
    address: addressOf("tax.india"),
    sources: [
      from("you", "Your trades, typed or from your broker's file."),
      from("rulebook", "Tax rates, months and free amounts, each with its first day."),
      from("yahoo", "Splits, bonus shares and dividends."),
      from("nse_files", "The name of each share."),
    ],
    model: EXPLAINS_NAMES,
    loop: loopOf(ROLES["master-orchestrator"]),
    context: CONTEXT,
    checks: [
      "The oldest purchase is matched first, as the rule asks.",
      "Each rate is the one that held on the day of the sale.",
      "A rule that nobody has checked at the official page is marked: one of six in the example.",
      AGENT_CHECK,
    ],
    yes: NOTHING_CHANGES,
  },
  limits: [
    "It is a calculation for a tax professional to look over, not tax advice.",
    "It holds for people who live in India, and leaves out futures, options and the extra tax on very high incomes.",
  ],
};
