import type { IconName } from "../lib/Icon";

export interface Page {
  to: string;
  name: string;
  icon: IconName;
  /** Other words a person may look for. */
  also?: string;
}

export interface Place extends Page {
  /** The question that this place answers. */
  asks: string;
  /** The pages in it, in the order in which one needs them. The first is the place itself. */
  pages: Page[];
}

/** The six places of Finbuzz. A line may only stand here when its page does something. */
export const PLACES: Place[] = [
  { to: "/app", name: "Today", icon: "day", also: "day start home morning brief", asks: "What happened, what does it mean for what I own, and what should I look at?", pages: [] },
  {
    to: "/app/agents", name: "Agents", icon: "gym", also: "agent gym task job mission", asks: "Can somebody do this whole job for me?",
    pages: [
      { to: "/app/agents", name: "Give a job", icon: "gym", also: "agent gym mission task" },
      { to: "/app/agents/earlier", name: "Earlier jobs", icon: "clock", also: "history replay" },
    ],
  },
  {
    to: "/app/research", name: "Research", icon: "search", asks: "What is worth a closer look, and what is wrong with it?",
    pages: [
      { to: "/app/research/market", name: "Health of the market", icon: "market", also: "nifty breadth advance decline" },
      { to: "/app/research/sectors", name: "Sectors", icon: "table", also: "themes rotation" },
      { to: "/app/research/news", name: "News", icon: "ask", also: "headlines" },
      { to: "/app/research/find", name: "Find shares", icon: "search", also: "screen filter" },
      { to: "/app/research/share", name: "One share", icon: "share", also: "stock company valuation" },
      { to: "/app/research/evidence", name: "Ask a document", icon: "files", also: "proof filing annual report pdf" },
    ],
  },
  {
    to: "/app/portfolio", name: "Portfolio", icon: "portfolio", asks: "How am I doing, and what could hurt me?",
    pages: [
      { to: "/app/portfolio", name: "What I own", icon: "portfolio", also: "holdings stress risk" },
      { to: "/app/portfolio/size", name: "Size and true cost", icon: "yours", also: "position charges" },
      { to: "/app/portfolio/build", name: "Build and rebalance", icon: "table", also: "allocation plan" },
      { to: "/app/portfolio/options", name: "Options and protection", icon: "strategy", also: "hedge put call" },
      { to: "/app/portfolio/goals", name: "Goals", icon: "approve", also: "retirement funds sip" },
      { to: "/app/portfolio/tax", name: "Tax", icon: "files", also: "capital gains" },
    ],
  },
  {
    to: "/app/lab", name: "Lab", icon: "strategy", asks: "Would my idea have worked?",
    pages: [
      { to: "/app/lab/test", name: "Test a strategy", icon: "strategy", also: "backtest rules strategies" },
      { to: "/app/lab/practice", name: "Practice", icon: "practice", also: "paper account virtual" },
      { to: "/app/lab/journal", name: "Journal", icon: "memory", also: "trades lessons" },
    ],
  },
  {
    to: "/app/harness", name: "Harness", icon: "services", asks: "How do my agents think, and what may they do?",
    pages: [
      { to: "/app/harness", name: "What they may do", icon: "services", also: "agents rules guard rails permissions" },
      { to: "/app/harness/memory", name: "Memory", icon: "memory", also: "notes remember" },
      { to: "/app/harness/services", name: "Services", icon: "services", also: "tools functions skills all" },
      { to: "/app/harness/files", name: "Files", icon: "files", also: "upload documents" },
      { to: "/app/harness/models", name: "Models", icon: "guide", also: "groq claude exams" },
      { to: "/app/harness/runs", name: "All runs", icon: "clock", also: "history earlier results" },
      { to: "/app/harness/improvement", name: "Improvement", icon: "improve", also: "learning improve lessons" },
    ],
  },
];

/** What a person must reach from everywhere. */
export const FOOT: Page[] = [
  { to: "/app/approvals", name: "Waiting for your yes", icon: "approve", also: "approvals yes no" },
  { to: "/app/settings/stop", name: "Stop switch", icon: "stop", also: "kill orders emergency" },
  { to: "/app/settings", name: "Settings", icon: "settings", also: "models sources schedules" },
];

/** What stands behind "Settings". It is no seventh place: one goes there now and then. */
export const SET: Place = {
  to: "/app/settings", name: "Settings", icon: "settings", asks: "How is Finbuzz set up?",
  pages: [
    { to: "/app/settings", name: "All settings", icon: "settings" },
    { to: "/app/settings/stop", name: "Stop switch", icon: "stop" },
    { to: "/app/settings/schedules", name: "Schedules", icon: "clock", also: "jobs by itself time" },
    { to: "/app/settings/sources", name: "Sources", icon: "table", also: "providers data yahoo nse" },
    { to: "/app/settings/health", name: "Health", icon: "check", also: "worker archive kept" },
    { to: "/app/settings/vault", name: "Keys", icon: "kept", also: "api key env" },
  ],
};

/** Found by a search, but not in the menu. */
export const HIDDEN: Page[] = [{ to: "/app/first", name: "Show me round", icon: "guide", also: "first visit start begin help example" }, { to: "/app/tour", name: "Guide to everything", icon: "guide", also: "help tour features" }];

/** The address of each of the seventeen features. */
export const FEATURE_AT: Record<string, string> = {
  day: "/app", gym: "/app/agents", portfolio: "/app/portfolio",
  ...Object.fromEntries(["market", "sectors", "news", "find", "share", "evidence"].map((k) => [k, `/app/research/${k}`])),
  ...Object.fromEntries(["size", "build", "options", "goals", "tax"].map((k) => [k, `/app/portfolio/${k}`])),
  ...Object.fromEntries(["test", "practice", "journal"].map((k) => [k, `/app/lab/${k}`])),
};

/** Where somebody stands: the place of an address. */
export const placeOf = (address: string): Place | undefined => {
  // After the sign-in the address ends with a slash.
  const path = address.replace(/\/+$/, "");
  return path === "/app" ? PLACES[0] : PLACES.slice(1).find((p) => path === p.to || path.startsWith(`${p.to}/`)) ?? (path.startsWith("/app/c/") ? PLACES[5] : undefined);
};

/** Words that lead to the services of a place too. */
export const FAMILIES: Record<string, string[]> = {
  "strategy strategies backtest test rules": ["quant.", "backtest."],
  "practice paper account": ["practice."],
  "memory notes remember": ["memory."],
  "improve learning improvement": ["improve."],
};
