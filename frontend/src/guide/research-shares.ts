import {
  AGENT_CHECK, AGENT_READS, EXPLAINS_NAMES, KEPT_CLOSED, KEPT_PRIVATE, NOTHING_CHANGES, ROLES, addressOf, from, loopOf,
} from "./behind";
import type { FeatureGuide } from "./shape";

const CONTEXT = { goes: AGENT_READS, keptBack: [KEPT_CLOSED, KEPT_PRIVATE] };

export const find: FeatureGuide = {
  key: "find",
  question: "Which shares fit what I look for?",
  forWhom: "Anyone who can say in a sentence what a company must have to be worth a look.",
  when: "On a quiet evening or a weekend, when you look for ideas.",
  give: [
    { what: "Where to look: an index, or your own list of shares", example: "Nifty 50", typed: "NIFTY50", leftOut: "Then you type your own list." },
    {
      what: "Your rules, one on each line", example: "Price at most 25 times the yearly profit, and more than 15% earned on the owners' money",
      typed: "Price on profit below 25\nReturn on equity above 15", leftOut: "Then you choose a ready set of rules.",
    },
    {
      what: "Or a sentence, which a model turns into rules", example: "Shares below 20 times their profit, with more than 15% earned and little debt",
      typed: "Shares with a P/E under 20, ROE over 15% and little debt under 0.5", leftOut: "You write the rules yourself.",
    },
  ],
  get: [
    "The shares that fit every rule, each with the figures that count.",
    "How many shares fell at which rule.",
    "The shares that nobody could judge, with the figure that is missing.",
  ],
  helps: {
    decision: "Which few companies deserve an evening of your time.",
    example: "Of 49 Nifty shares, 29 fell at the first rule and 10 at the second, so 10 are left to look at.",
    samples: ["find__screens.filter"],
  },
  steps: [
    "Open Research, then Find shares.",
    "Keep the two example rules, or write your own.",
    "Press “Find shares” and wait: every share of the index is looked at.",
    "Pick one name from the list and open it.",
  ],
  next: [
    { key: "share", why: "Look at one name of the list with its accounts and warnings.", opens: "research.company", brings: [{ what: "the share", into: "symbol" }] },
    { key: "build", why: "Let a plan choose among these shares, inside your limits.", opens: "portfolio.build", brings: [{ what: "the shares of the list", into: "shares" }] },
    { key: "journal", why: "Write down why a name caught your eye.", opens: "journal.new_idea", brings: [{ what: "the share", into: "symbol" }] },
  ],
  agent: {
    role: ROLES["stock-screening"],
    effort: "normal",
    task: "Filter the Nifty 50 (NIFTY50) by two rules: price on profit below 25, and return on equity above 15. Say how many shares were looked at, how many fit and how many could not be judged.",
    change: [
      { word: "Nifty 50 (NIFTY50)", to: "another index" },
      { word: "price on profit below 25, and return on equity above 15", to: "your rules" },
    ],
    needs: ["screens.filter"],
    sees: "names",
    withFigures: "Filter the Nifty 50 for cheap companies that earn well. Show me the rules you made of that, and what they would miss.",
  },
  behind: {
    services: [
      { id: "screens.read_filter", name: "Turn words into filter rules", does: "A model turns your sentence into rules. You check them." },
      { id: "screens.filter", name: "Filter shares by your rules", does: "Keeps the shares for which every rule holds." },
      { id: "screens.canslim", name: "CANSLIM screen", does: "Scores shares by a known method for strong growth." },
      { id: "screens.vcp", name: "Volatility contraction screen", does: "Looks for prices that swing less and less near their high." },
      { id: "screens.relative_strength", name: "Relative strength ranking", does: "Puts shares in order by their rise over 3 to 12 months." },
      { id: "screens.shortlist", name: "Shortlist of several screens", does: "Lays the lists of several screens side by side." },
    ],
    address: addressOf("screens.filter"),
    sources: [
      from("nse_files", "Daily prices of every member."),
      from("yahoo", "Yearly accounts, splits and dividends."),
      from("index_history", "Which shares the index held on that day."),
      from("frankfurter", "The rupee, for companies that report in dollars."),
      from("you", "Your rules and your own list."),
    ],
    model: {
      works: "in one part",
      who: "GPT-OSS 120B on Groq's free plan, then Qwen on Groq, then Claude.",
      does: "It turns a sentence into rules and never picks a share. The filter itself is code.",
    },
    loop: loopOf(ROLES["stock-screening"]),
    context: { goes: ["For a sentence: only your words, to turn them into rules.", ...AGENT_READS], keptBack: [KEPT_CLOSED, KEPT_PRIVATE] },
    checks: [
      "A figure that is not known never counts as good: the share is listed as not judged.",
      "Accounts count only if they were public on that day.",
      AGENT_CHECK,
    ],
    yes: NOTHING_CHANGES,
  },
  limits: [
    "A share on the list fits your rules, and that is all it says.",
    "The free source lacks some quarters of Indian companies, so few of them get a full growth score.",
  ],
};

export const share: FeatureGuide = {
  key: "share",
  question: "What stands behind this share, and what is wrong with it?",
  forWhom: "Anyone who owns a share, or thinks about one, and wants more than its price.",
  when: "Before you decide about a share, and after the company has told its yearly results.",
  give: [
    { what: "The share", example: "Titan", typed: "TITAN", leftOut: null },
    { what: "Up to five similar companies", example: "None", leftOut: "The comparison with others is missing, and the page says so." },
    { what: "Figures you read in the report yourself", example: "None", leftOut: "It uses the figures of its sources." },
    { what: "An earlier day", example: "Today", leftOut: "It takes what is known today." },
  ],
  get: [
    "Up to five years of sales, profit, debt and cash.",
    "Warning signs in the accounts, from published tests.",
    "A range of value with its assumptions, never one number.",
    "A chart with averages, and the prices at which the share turned before.",
    "A list of every part that could not be done, and why.",
  ],
  helps: {
    decision: "Whether you believe what today's price already takes for granted.",
    example: "At ₹4,776, Titan's price takes profit growth of 40 to 54% a year for granted, while sales grew 31% a year.",
    samples: ["share__research.fair_value"],
  },
  steps: [
    "Open Research, then One share.",
    "Type the name of the share and press Enter.",
    "Read the warnings first, then the range of value.",
    "Look at the list of parts that are missing.",
  ],
  next: [
    { key: "size", why: "Work out how many shares would fit your risk.", opens: "risk.position_size", brings: [{ what: "the last price", into: "entry" }, { what: "the next level below it", into: "stop" }] },
    { key: "evidence", why: "Ask the company's own documents about a warning.", opens: "research.find_in_filings", brings: [{ what: "the share", into: "symbols" }] },
    { key: "journal", why: "Write down what you believe, and what would prove you wrong.", opens: "journal.new_idea", brings: [{ what: "the share", into: "symbol" }, { what: "the last price", into: "planned_entry" }] },
  ],
  agent: {
    role: ROLES["master-orchestrator"],
    effort: "normal",
    task: "Make a dossier on Titan (TITAN). Give the last price, the growth of sales and the debt. Add the growth that today's price assumes, with the lowest and the highest case. Name every part that is missing.",
    change: [{ word: "Titan (TITAN)", to: "your share" }],
    needs: ["research.company", "research.fair_value"],
    sees: "names",
    withFigures: "Make a dossier on Titan. Write the strongest reasons against it, each with its figure and its source.",
  },
  behind: {
    services: [
      { id: "research.company", name: "Company report", does: "Puts price, accounts, warnings, value and filings on one page." },
      { id: "research.fair_value", name: "Fair value range", does: "Works out which growth today's price takes for granted." },
      { id: "research.forensic", name: "Forensic accounts check", does: "Runs three published tests on the accounts." },
      { id: "charts.look", name: "Chart with trend and levels", does: "Finds the trend, and the prices at which the share turned." },
    ],
    address: addressOf("research.company"),
    sources: [
      from("nse_files", "Prices, and the figures of the company's results."),
      from("yahoo", "Yearly accounts, splits and dividends."),
      from("google_news", "Headlines with their links."),
      from("index_history", "Which sector lists hold the share."),
      from("you", "Filings that you saved."),
    ],
    model: EXPLAINS_NAMES,
    loop: loopOf(ROLES["master-orchestrator"]),
    context: CONTEXT,
    checks: [
      "Accounts count from the day on which they were public, never earlier.",
      "Where a results page and the data differ, a table shows both.",
      "A figure that is missing gives no result, never a good one.",
      AGENT_CHECK,
    ],
    yes: NOTHING_CHANGES,
  },
  limits: [
    "It gives no rating and no target price: a range follows from its assumptions, and small changes move it a lot.",
    "Banks, insurers and lenders get no score, because the tests were not made for them.",
  ],
};

export const evidence: FeatureGuide = {
  key: "evidence",
  question: "Does the document really say that?",
  forWhom: "Anyone who was told a figure and wants to see the page on which it stands.",
  when: "When an annual report comes out, or when a message or an article quotes a number.",
  give: [
    { what: "A document with figures", example: "The yearly report of Example Textiles Limited, a made-up company", leftOut: null },
    { what: "Your question", example: "Why did cash from operations fall while revenue rose?", leftOut: null },
    { what: "Or a text whose numbers you doubt", example: "Total borrowings were Rs 500 crore in FY2026.", leftOut: "You ask a question instead." },
  ],
  get: [
    "An answer in which each figure leads to its page and its cell.",
    "For a text: each number marked as proven, different or not checked.",
    "Every table of the file, cell by cell.",
  ],
  helps: {
    decision: "Whether you can rely on a number that somebody gave you.",
    example: "Revenue rose 14.3% to ₹1,248.6 crore while cash from operations fell 57.0% to ₹38.2 crore, each traced to its cell.",
    samples: ["evidence__files.explain"],
  },
  steps: [
    "Open Research, then Ask a document.",
    "Choose the example report, or bring your own file.",
    "Type a question, or paste the text you doubt.",
    "Press “Check it” and follow a figure to its page.",
  ],
  next: [
    { key: "share", why: "Set what the document says beside the price and the accounts.", opens: "research.company", brings: [{ what: "the company", into: "symbol" }] },
    { key: "journal", why: "Keep the passage as a reason for your idea.", opens: "journal.new_idea", brings: [{ what: "the passage with its page", into: "reasons" }] },
  ],
  agent: {
    role: ROLES["master-orchestrator"],
    effort: "normal",
    task: "Read the attached report of Example Textiles Limited. Say why cash from operations fell while revenue rose, with the page of each figure. Then name what the report leaves open.",
    change: [
      { word: "Example Textiles Limited", to: "your company" },
      { word: "why cash from operations fell while revenue rose", to: "your question" },
    ],
    needs: ["files.read", "files.explain"],
    sees: "figures",
    withFigures: null,
  },
  behind: {
    services: [
      { id: "files.read", name: "Read a file", does: "Opens a file and lists its pages, tables and figures." },
      { id: "files.explain", name: "Explain figures from a file", does: "Answers a question about the figures in a file." },
      { id: "files.check_text", name: "Check a text against a document", does: "Compares each number of a text with the file." },
      { id: "research.save_filing", name: "Save a filing as evidence", does: "Cuts a long document into pieces, each with its page." },
      { id: "research.find_in_filings", name: "Find in filings", does: "Finds the passage that answers a question. No model takes part." },
    ],
    address: addressOf("files.explain"),
    sources: [from("you", "Your file. You decide for each file whether a model may read it.")],
    model: {
      works: "in one part",
      who: "GPT-OSS 120B on Groq's free plan, with Claude as its backup.",
      does: "It writes the words and leaves a place for each figure. Code puts in the figure that it read in the file.",
    },
    loop: loopOf(ROLES["master-orchestrator"]),
    context: {
      goes: ["Your question, and the figures of the file, each with its name and period.", ...AGENT_READS],
      keptBack: ["A file that you closed to models. Its figures stay on this Mac.", KEPT_PRIVATE],
    },
    checks: [
      "Your file is opened in a closed box without network and keys.",
      "An answer in which the model wrote a figure of its own is thrown away.",
      "A sentence that may not fit its figure is marked with the word Check.",
      "An answer that reads like advice is held back.",
    ],
    yes: "Reading changes nothing. When you save a filing and something in it looks doubtful, Finbuzz asks you first.",
  },
  limits: [
    "It checks figures and quotes, not what the words around them claim.",
    "The model has not passed Finbuzz's exam for this work, and the answer says so.",
  ],
};
