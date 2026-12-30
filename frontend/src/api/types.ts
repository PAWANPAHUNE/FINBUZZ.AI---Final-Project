// What the server says, written by hand from services/kit.py, core/contracts.py and web/*.py.
// tests/app/test_spa.py fails when a field is missing here.

/** A decimal comes as text, so that no digit is lost. Show it with lib/figures, never add it up. */
export type Value = string | number | boolean | null;
export type OutputClass = "data" | "calculation" | "commentary" | "security_opinion";
export type Known = "ok" | "partial" | "stale";

export interface Fact {
  label: string;
  value: Value;
  /** INR, USD, %, x, shares, days, or empty. */
  unit: string;
  how: string;
}

export interface Table {
  title: string;
  columns: string[];
  rows: Value[][];
  /** One for each column, or none at all. */
  units: string[];
  /** Headlines: other people's words, which no model was shown. */
  told: boolean;
}

export type ChartKind = "line" | "bar" | "area" | "candles" | "scatter" | "heat" | "pie";

export interface Mark {
  x?: Value;
  y?: Value;
  label?: string;
  [more: string]: unknown;
}

export interface Chart {
  title: string;
  kind: ChartKind;
  x: Value[];
  /** Name to values, each as long as x. For candles: open, high, low, close. */
  series: Record<string, Value[]>;
  unit: string;
  marks: Mark[];
}

/** What stands in `run.result.payload` of a service. Use `answerOf(run)`: the server keeps
 *  `status`, `sources` and `as_of` beside the payload, and it puts them back. */
export interface Answer {
  headline: string;
  facts: Fact[];
  tables: Table[];
  charts: Chart[];
  notes: string[];
  /** Ids from the file store. */
  files: string[];
  data: Record<string, unknown>;
  status: Known;
  reason_code: string;
  output_class: OutputClass;
  as_of: string | null;
  market: string;
  sources: SourceRef[];
  /** Words of a model about the result. "" when there are none. */
  text?: string;
  /** Why there is no text, or what the model did not see. */
  text_note?: string;
  /** Figures without proof that were taken out of the text. */
  removed?: number;
  model?: string;
  /** False: the model has not passed the exam for this work. Say so. */
  qualified?: boolean;
  /** A workflow and the Gym give one answer for each step instead. */
  parts?: Part[];
  /** Steps of a workflow that were left out, with the reason. */
  left_out?: string[];
}

export interface Part extends Omit<Answer, "sources" | "status" | "as_of"> {
  step?: string;
  title: string;
}

export interface Rights {
  store: boolean;
  display_owner: boolean;
  display_others: boolean;
  ai_process: boolean;
  derive: boolean;
  redistribute: boolean;
  paper_trading: boolean;
  mcp_deliver: boolean;
  external_ai: boolean;
  delay_min: number;
}

export interface SourceRef {
  provider: string;
  dataset: string;
  retrieved_at: string;
  licence_id: string;
  rights: Rights;
  hash: string;
}

export type ResultStatus =
  | Known
  | "missing" | "not_entitled" | "not_evaluable" | "provider_error" | "error"
  | "blocked_unverified" | "blocked_policy" | "blocked_gate" | "blocked_risk" | "blocked_budget";

export interface Result {
  schema_version: number;
  status: ResultStatus;
  /** "synthetic" or "fixture": made-up data. Say so above the result. */
  provenance_kind: "licensed" | "byok" | "fixture" | "synthetic";
  reason_code: string;
  market: string;
  /** null: there is no answer. `run.reason` says why. */
  payload: Record<string, unknown> | null;
  output_class: OutputClass;
  sources: SourceRef[];
  as_of: string;
  capability: string;
  run_id: string;
}

export type Widget =
  | "text" | "long" | "number" | "date" | "tick" | "choice" | "list" | "lines" | "several"
  | "rows" | "boxes" | "cards" | "json" | "rules" | "file" | "idea" | "portfolio" | "account";

/** One box of a form. `path` is its name when it is sent. */
export interface Field {
  name: string;
  path: string;
  label: string;
  widget: Widget;
  help: string;
  options?: Value[] | null;
  required: boolean;
  /** Needed whatever else is typed. */
  must: boolean;
  empty: boolean;
  items?: string | null;
  whole?: boolean;
  usual: unknown;
  /** The text the box starts with. For a tick: true or false. */
  start: Value;
  yours?: string;
  /** The example in one line, to stand beside the box. */
  example?: string;
  /** Filled with what the person saved before. */
  own?: boolean;
  /** Boxes inside a group: boxes, several, rules. */
  fields?: Field[];
  /** The columns of `rows`: one row a line, columns split by | or a tab. */
  columns?: Field[];
  cards?: Field[][];
  ideas?: { id: string; text: string }[];
  choices?: { value: string; text: string }[];
  /** The words for "nothing chosen". */
  none?: string;
}

export interface Capability {
  id: string;
  service: string;
  title: string;
  does: string;
  items: string[];
  /** Changes the person's own records. */
  writes: boolean;
  private: boolean;
  /** A model may put the result into words. */
  explains: boolean;
  example: Record<string, unknown>;
  fields: Field[];
  schema: Record<string, unknown>;
}

/** A capability with its boxes filled for this person. */
export interface Form extends Capability {
  slow: boolean;
  has_example: boolean;
  /** Why it is built but switched off. "" when it is on. */
  off: string;
  /** An old page that does this better than a form. */
  own_page: string;
  /** What the person saved, as the text of a box by its path. It takes the place of the example's. */
  mine: Record<string, string>;
  /** Nothing of the example stays beside `mine`: what stands there is about this person only. */
  mine_whole: boolean;
  /** Shares owned, by symbol, for a page where another share can be picked. */
  held: Record<string, string>;
  /** What a box of the kind `file` can choose from. */
  /** `made`: a run wrote it, nobody brought it. */
  files: { id: string; name: string; made?: boolean }[];
}

export interface Service {
  name: string;
  capabilities: Capability[];
}

export type RunStatus = "queued" | "running" | "paused" | "done" | "failed" | "cancelled";
export type RunKind = "ask" | "service" | "gym" | "workflow" | "exam" | "improve";

export interface Step {
  id: number;
  key: string;
  kind: "model" | "tool" | "check" | "failure" | "memory";
  name: string;
  request: Record<string, unknown>;
  response: Record<string, unknown>;
  ms: number;
  at: string;
  task_class: string | null;
  provider: string | null;
  prompt_name: string | null;
  prompt_digest: string | null;
  qualified: boolean | null;
  input_tokens: number;
  cached_tokens: number;
  output_tokens: number;
  first_token_ms: number | null;
  basis: "free" | "plan" | "paid" | null;
  charged_usd: string;
  list_price_usd: string;
}

export interface Run {
  id: string;
  tenant_id: string;
  user_id: string;
  kind: RunKind;
  /** The capability of a service, the workflow, or "". */
  ref: string;
  title: string;
  input: Record<string, unknown>;
  privacy: "public" | "personal";
  status: RunStatus;
  /** `status` in words: "Done", "No answer", "No longer kept" ... Show this one. */
  state: string;
  has_answer: boolean;
  reason_code: string;
  reason: string;
  resume_at: string | null;
  wanted: string | null;
  progress: string;
  /** Text that is being written now. Unchecked: mark it as such. */
  partial: string;
  result: Result | null;
  steps: Step[];
  turn: number;
  parent_id: string | null;
  created_at: string;
  /** When a worker took it, or null while it waits. */
  started_at: string | null;
  finished_at: string | null;
  /** Null while it still holds. */
  outdated: Outdated | null;
}

/** Why an answer no longer holds, as a finished sentence without its last stop. */
export interface Outdated {
  code: "your_records" | "new_way" | "new_day" | "more_data";
  why: string;
  since: string;
}

/** What a page asks for (web/answers.py). */
export interface Ask {
  capability: string;
  given: Record<string, unknown>;
  /** The newest answer of this service, whatever was typed for it. */
  any_values?: boolean;
  /** Work it out again when it is out of date. */
  renew?: boolean;
}

/** The newest saved answer to an `Ask`. One of an example never counts. */
export interface Last {
  capability: string;
  state: "there" | "no_answer" | "none" | "missing" | "writes" | "wrong";
  /** Without its steps. */
  run: Run | null;
  day: string | null;
  made_at: string | null;
  outdated: Outdated | null;
  /** The run that makes the newer answer. The old one stays on the page until it is done. */
  renewing: string | null;
  last_try: { run: string; at: string | null; why: string } | null;
  problems?: { field: string; where: string; problem: string }[];
}

/** What can follow an answer (web/after.py). Only what the person typed stands in it. */
export interface After {
  agent_task: { role: { id: string; name: string }; effort: Effort; button: string; task: string; files: string[] } | null;
  why_not: string;
  next: { key: string; title: string; why: string; opens: string; service: string; there: boolean; values: Record<string, unknown> }[];
}

/** The day, from what is saved (web/today/page.py). Each value has its day. */
export interface Today {
  day: string;
  market: { says: string; day: string | null; status: "ok" | "partial" | "stale" | "none"; value: Value; change_percent: Value; source: string | null; run: string | null; feature: string };
  money: {
    says: string; change: Value; change_percent: Value; value: Value; day: string | null; since: string | null; holdings: number;
    not_counted: { name: string; why: string }[]; movers: { symbol: string; name: string; change: Value; change_percent: Value }[];
    notes: string[]; run: string | null; status: string;
  } | null;
  look_at: {
    rule: string; title: string; why: string; figure: { label: string; value: Value; unit: string } | null; limit: string | null;
    source: string | null; day: string | null; feature: string; opens: string; brings: Record<string, unknown>; button: string;
  }[];
  more: { rule: string; title: string; feature: string; opens: string; brings: Record<string, unknown> }[];
  /** Rules that nobody could check. "Nothing to look at" may only be said when this is empty too. */
  not_looked_at: { rule: string; why: string }[];
  since: { run: string; title: string; kind: string; state: string; at: string; says: string }[];
  more_since: number;
  waiting: { id: string; says: string; run: string | null; asked_at: string }[];
  renewing: { what: string; since: string }[];
}

/** A run in the list of the last fifty. */
export interface RunLine {
  id: string;
  kind: RunKind;
  ref: string;
  title: string;
  status: RunStatus;
  state: string;
  has_answer: boolean | null;
  /** The ready job that it was, when it was one. */
  mission: string | null;
  reason: string;
  reason_code: string;
  resume_at: string | null;
  created_at: string;
  seconds: string | number | null;
  models: string | null;
}

/** A company or an index as people call it. */
export interface Named {
  symbol: string;
  name: string;
  kind: string;
  market: string;
}

export interface Approval {
  id: string;
  run_id: string | null;
  action: string;
  says: string;
  /** Exactly what the yes covers. Show every value. */
  given: Record<string, unknown>;
  asked_at: string;
  expires_at: string;
}

export interface Agent {
  id: string;
  name: string;
  does: string;
  engine: string;
  private: boolean;
  asks: string[];
  skills: string[];
}

export type Effort = "quick" | "normal" | "deep";

export interface Task {
  task: string;
  effort?: Effort;
  engine?: "auto" | "groq" | "claude";
  agent?: string;
  limits?: string[];
  files?: string[];
  programs?: boolean;
}

export interface File {
  id: string;
  name: string;
  kind: "csv" | "xlsx" | "pdf" | "image" | "html" | "text" | "other";
  size: number;
  sha256: string;
  /** "local": no model may read it. */
  privacy: "local" | "model";
  run_id: string | null;
  created_at: string;
  locked: boolean;
}

export interface WorkflowStep {
  id: string;
  uses: string;
  given: Record<string, unknown>;
  says: string;
  after: string[];
  when: Record<string, unknown> | null;
  if_missing: "stop" | "skip";
}

export interface Workflow {
  id: string;
  title: string;
  does: string;
  items: string[];
  inputs: Record<string, Record<string, unknown>>;
  required: string[];
  example: Record<string, unknown>;
  steps: WorkflowStep[];
  shows: string[];
  headline: string;
  [more: string]: unknown;
}

export interface Schedule {
  name: string;
  title: string;
  capability: string;
  at: string;
  earliest: string;
  is_on: boolean;
  days: {
    name: string;
    day: string;
    status: string;
    is_late: boolean;
    run_id: string | null;
    run_status: RunStatus | null;
  }[];
}

export interface Item {
  key: string;
  name: string;
  does: string;
  inventory: "upstream" | "added" | "ideas";
  service: string;
  part: number;
  india: "full" | "part" | "paid" | "us" | "us-paid";
  note: string;
  status: string;
  mine: { note: string; starred: boolean };
}

export interface Models {
  worker_alive: boolean;
  classes: {
    name: string;
    means: string;
    models: { id: string; exam: Record<string, unknown> | null }[];
  }[];
  limits: {
    model: string;
    provider: string;
    basis: string;
    requests_left: number | null;
    requests_limit: number | null;
    plan_used: unknown;
    stopped: unknown;
    /** Why it cannot be asked at all, whatever is left of it. */
    off: string | null;
    rests_until: string | null;
  }[];
  speed: Record<string, Value>[];
}

export interface Shell {
  email: string;
  founder: boolean;
  /** Questions that wait for a yes. */
  waiting: number;
  stop: "never set" | "stopped" | "open";
  /** The demo account: holdings and trades are invented. */
  made_up: boolean;
}
