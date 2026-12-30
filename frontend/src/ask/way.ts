// The ask bar says before a press what it will do: open something, ask, or give the job to the agents.

export type Way = "open" | "ask" | "agents";

const QUESTION = /^(what|when|where|which|who|whom|whose|why|how|is|are|was|were|do|does|did|can|could|should|would|will|has|have|kya|kab|kitna|kitne|kaise|kyun|kaun)\b/i;
/** Words with which somebody gives away work. */
const JOB = /\b(go through|look through|check|compare|find|build|make|write|prepare|work out|analy[sz]e|review|plan|summari[sz]e|rank|list|give me|tell me|show me|help me|read|size|test|screen|research|explain)\b/i;
/** Several steps, or a result to be made of them. */
const STEPS = /\b(and then|then|after that|and (?:tell|write|give|show|compare|size|work|find|say|make|name|check|sell|plan)|with (?:its|their|all)|step by step|three|report|every|all my|my whole|each)\b/i;
const LONG = 90;

/** What a typed text most likely wants. `opens`: a page, a service or a share has this very name. */
export function wayOf(typed: string, opens: boolean): Way {
  const text = typed.trim(), words = text.split(/\s+/).filter(Boolean).length;
  if (!text) return "open";
  const asks = text.endsWith("?") || QUESTION.test(text);
  if (opens && !asks && words <= 4) return "open";
  if (STEPS.test(text) && (JOB.test(text) || text.length > LONG)) return "agents";
  if (asks) return text.length > LONG * 2 ? "agents" : "ask";
  if (JOB.test(text) && words > 3) return "agents";
  return words <= 2 && opens ? "open" : text.length > LONG ? "agents" : "ask";
}

/** One line of what the bar could do. `to`: only a line that opens something has it. */
export interface Line { way: Way; to?: string; name: string; about: string; share?: boolean }
export interface Shares { symbol: string; name: string; kind: string; market: string }

/** Few and plain words may be the name of a share. A question or a task is not looked up. */
export const mayBeName = (typed: string) => {
  const text = typed.trim(), words = text.split(/\s+/).length;
  return text.length > 1 && words <= 4 && !text.endsWith("?") && !QUESTION.test(text) && !(words > 3 && JOB.test(text));
};

const MOST_SHARES = 3, MOST_PAGES = 3;
export const SAYS: Record<Way, [short: string, whole: string]> = {
  open: ["Opens it", "Open"],
  ask: ["Asks Finbuzz", "Ask, and get one answer with its proof"],
  agents: ["The agents take this", "Give the whole job to the agents"],
};

/** Everything the bar offers for a text, the likeliest first. */
export function linesOf(typed: string, pages: { to: string; name: string; about: string }[], shares: Shares[]): Line[] {
  const text = typed.trim(), low = text.toLowerCase();
  if (!text) return [];
  const opens = pages.slice(0, MOST_PAGES).map((p): Line => ({ way: "open", to: p.to, name: p.name, about: p.about }));
  const held = shares.slice(0, MOST_SHARES).map((s): Line => ({
    way: "open", share: true, name: s.name, about: `${s.kind === "index" ? "Index" : "Share"}${s.name === s.symbol ? "" : `, ${s.symbol}`}${s.market === "US" ? ", in the USA" : ""}`,
    to: `/app/research/share/${encodeURIComponent(s.symbol)}${s.market === "IN" ? "" : `?market=${s.market}`}`,
  }));
  // A page that is called so goes first: "tax" is a page, "infosys" is not.
  const found = pages[0]?.name.toLowerCase().startsWith(low) ? [...opens, ...held] : [...held, ...opens];
  const ask: Line = { way: "ask", name: text, about: SAYS.ask[1] }, agents: Line = { way: "agents", name: text, about: SAYS.agents[1] };
  const way = wayOf(text, found.length > 0);
  return way === "open" ? [...found, ask, agents] : way === "ask" ? [ask, agents, ...found] : [agents, ask, ...found];
}
