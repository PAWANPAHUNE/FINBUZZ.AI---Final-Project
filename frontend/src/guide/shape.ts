// The shape of the guide: what a person reads about a feature, and what really runs behind it.
// Every text is meant for a person who never read about markets or AI. What only a program or a
// curious reader needs (ids, addresses, field names) has a field of its own.

export type FeatureKey =
  | "day" | "market" | "sectors" | "news" | "find" | "share" | "evidence" | "size" | "portfolio"
  | "build" | "goals" | "tax" | "options" | "test" | "practice" | "journal" | "gym";

export type PlaceKey = "today" | "agents" | "research" | "portfolio" | "lab" | "harness";

export interface Give {
  what: string;
  /** The value that is filled in, in plain words. */
  example: string;
  /** The value letter by letter, when the field wants another way of writing. */
  typed?: string;
  /** What happens when it is left out. null: it is needed. */
  leftOut: string | null;
}

export interface Helps {
  /** The decision that gets easier. */
  decision: string;
  /** One sentence. Its figures stand in the samples. */
  example: string;
  /** Files of `faces/samples` that hold these figures. */
  samples: string[];
}

export interface Next {
  key: FeatureKey;
  why: string;
  /** The service that opens. */
  opens: string;
  /** Which values go along, and into which field of that service. */
  brings: { what: string; into: string }[];
}

export type RoleId =
  | "master-orchestrator" | "market-intelligence" | "sector-intelligence" | "stock-screening"
  | "risk-management" | "portfolio-construction" | "backtesting" | "performance-coach" | "trade-execution";

export interface Role {
  id: RoleId;
  name: string;
  /** Whose model works for this role at normal effort. A judgement always goes to Claude. */
  engine: "Claude" | "Groq";
  /** The most it may use at normal effort. */
  calls: number;
  tokens: number;
  minutes: number;
}

export interface AgentTask {
  role: Role;
  effort: "quick" | "normal" | "deep";
  /** The task for *Give this to an agent*, written out with the example. */
  task: string;
  /** Words of the task that make place for the person's own. */
  change: { word: string; to: string }[];
  /** Services the task needs. The role may use each of them. */
  needs: string[];
  /** What the agent sees of the results: their figures, or only the name of each figure. */
  sees: "figures" | "names";
  /** The same job with a judgement. It needs `sees: "figures"`. */
  withFigures: string | null;
}

export interface Service {
  id: string;
  /** Its title in Finbuzz. */
  name: string;
  does: string;
}

export interface Source {
  id: string;
  name: string;
  gives: string;
  /** May a hosted model read its figures? `stays`: they stay on this Mac until the owner allows it. */
  right: "model may read" | "stays here";
}

export interface Behind {
  services: Service[];
  address: { starts: string; reads: string };
  sources: Source[];
  model: { works: "never" | "if you ask" | "in one part" | "leads the work"; who: string; does: string };
  loop: { alone: string; turns: string; tools: string; limits: string };
  context: { goes: string[]; keptBack: string[] };
  checks: string[];
  /** What waits for a yes. */
  yes: string;
}

export interface FeatureGuide {
  key: FeatureKey;
  question: string;
  forWhom: string;
  when: string;
  give: Give[];
  get: string[];
  helps: Helps;
  steps: string[];
  next: Next[];
  agent: AgentTask;
  behind: Behind;
  limits: string[];
}

export interface PlaceGuide {
  key: PlaceKey;
  name: string;
  question: string;
  /** Who comes here, and when. */
  when: string;
  holds: string[];
  features: FeatureKey[];
  /** What to do first in this place. */
  first: string;
}
