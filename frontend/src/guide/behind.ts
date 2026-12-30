import type { Behind, Role, RoleId, Source } from "./shape";

// What is true for many features stands here once. guide.test.ts compares it with the code.

const role = (id: RoleId, name: string, engine: Role["engine"], calls: number, tokens: number, minutes: number): Role =>
  ({ id, name, engine, calls, tokens, minutes });

/** From src/finbuzz/agents/roles. */
export const ROLES: Record<RoleId, Role> = {
  "master-orchestrator": role("master-orchestrator", "Lead agent", "Claude", 12, 80_000, 15),
  "market-intelligence": role("market-intelligence", "Market analyst", "Claude", 10, 60_000, 12),
  "sector-intelligence": role("sector-intelligence", "Sector analyst", "Groq", 8, 40_000, 10),
  "stock-screening": role("stock-screening", "Share finder", "Groq", 8, 40_000, 10),
  "risk-management": role("risk-management", "Risk analyst", "Claude", 10, 70_000, 12),
  "portfolio-construction": role("portfolio-construction", "Portfolio builder", "Claude", 12, 80_000, 15),
  "backtesting": role("backtesting", "Backtest analyst", "Claude", 12, 80_000, 20),
  "performance-coach": role("performance-coach", "Trading coach", "Claude", 8, 40_000, 10),
  "trade-execution": role("trade-execution", "Order agent", "Groq", 8, 40_000, 10),
};

const KNOWN = {
  yahoo: ["Yahoo Finance", "stays here"],
  nse_files: ["NSE (stock exchange)", "stays here"],
  nse_old_days: ["NSE (earlier years)", "stays here"],
  index_history: ["Lists of past index members", "model may read"],
  amfi: ["AMFI fund values", "stays here"],
  treasury: ["US Treasury", "model may read"],
  frankfurter: ["Frankfurter, rates of the European Central Bank", "stays here"],
  rbi_rates: ["RBI rates", "stays here"],
  nsdl: ["NSDL foreign investment", "stays here"],
  google_news: ["Google News", "stays here"],
  economic_times: ["Economic Times", "stays here"],
  mint: ["Mint", "stays here"],
  businessline: ["BusinessLine", "stays here"],
  rulebook: ["Finbuzz's dated rule book", "model may read"],
  you: ["You", "model may read"],
} as const;

export const from = (id: keyof typeof KNOWN, gives: string): Source => ({ id, name: KNOWN[id][0], gives, right: KNOWN[id][1] });

export const addressOf = (service: string): Behind["address"] =>
  ({ starts: `POST /api/capabilities/${service}/runs`, reads: "GET /api/runs/{run_id}" });

const EXPLAINS = "GPT-OSS 120B on Groq's free plan, with Claude as its backup.";
/** *Explain this to me*, when a source is closed to models. */
export const EXPLAINS_NAMES: Behind["model"] = {
  works: "if you ask", who: EXPLAINS,
  does: "Code works out everything. Press Explain, and a model writes plain words. It sees the name of each figure, not its value.",
};
/** *Explain this to me*, when every source may be read. */
export const EXPLAINS_FIGURES: Behind["model"] = {
  works: "if you ask", who: EXPLAINS,
  does: "Code works out everything. Press Explain, and a model reads the result and puts it into plain words.",
};

const inIndia = (n: number) => n.toLocaleString("en-IN");

/** No loop of its own; and the loop of the role that gets the task. */
export const loopOf = (r: Role): Behind["loop"] => ({
  alone: "No loop: one press runs one fixed piece of code to its end.",
  turns: `An agent takes at most ${r.calls} calls to a model in ${r.minutes} minutes. It stops after three steps without anything new.`,
  tools: "In a turn it can find a service, open it, use it, calculate, or write down a decision. At most four actions a turn.",
  limits: `At most ${inIndia(r.tokens)} tokens, which are pieces of words, for the whole task. One call is kept for the answer.`,
});

/** What goes into the window of an agent. */
export const AGENT_READS = [
  "Your task, the rules you set for it, and those of your notes that fit.",
  "The four services that fit best, with the form of the first.",
  "Each result in short: at most 20 figures and 8 rows of a table.",
];
export const KEPT_CLOSED =
  "Figures of a source that no model may read. The agent gets an empty place with a name, and code fills it in.";
export const KEPT_PRIVATE = "Your private notes. The agent is told only that they were held back.";

export const AGENT_CHECK =
  "In an agent's answer every number must lead to a result, a note or your own words. One without proof is taken out.";
export const NOTHING_CHANGES = "Nothing. It only reads and calculates, so there is nothing to agree to.";
