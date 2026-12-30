// The story of a run, as GET /api/runs/{id}/harness gives it. What each value means:
// docs/architecture/harness-view.md. Every value was saved with the run. null: not recorded, or not
// for this reader; then `not_recorded` or `held_back` says so.

export type TurnState = "next" | "now" | "done" | "failed" | "refused" | "skipped";
export type TurnKind = "model" | "service" | "source" | "sum" | "program" | "helper" | "search" | "decision" | "code";
export type Saw = "figures" | "places" | "nothing";
export interface Named { id: string; name: string }

export interface Turn {
  id: string;
  step: number | null;
  parent: string | null;
  state: TurnState;
  kind: TurnKind;
  agent: Named | null;
  title: string;
  asked: string | null;
  came: string | null;
  /** The model's own reason, in its own words. Mark it as such. */
  why: string | null;
  found_by: string | null;
  uses: string | null;
  ref: string | null;
  sources: { name: string; what: string; fetched_at: string; model_may_read: boolean }[];
  day: string | null;
  /** When it was saved. It began `ms` before that. */
  at: string | null;
  ms: number | null;
  model: string | null;
  tokens: { read: number; written: number; from_store: number } | null;
  paid_by: "free" | "plan" | "paid" | null;
  model_saw: Saw | null;
}

export interface Planned { id: string; part: string; who: Named | null; state: TurnState; turn: string | null; after: string[]; asks_you: boolean }
export interface Check { name: string; result: "passed" | "found" | "not_checked"; says: string; turn: string | null; at: string | null }
export interface Yours { id: string; says: string; state: "waiting" | "yes" | "no" | "too old"; asked_at: string; decided_at: string | null; turn: string | null }

export interface AnswerRef {
  /** `payload[where].slice(start, end)` is the figure. */
  where: string;
  start: number;
  end: number;
  text: string | null;
  proof: "service" | "sum" | "read" | "you" | "none";
  turns: string[];
  label: string | null;
  how: string | null;
}

export interface Story {
  version: number;
  run: {
    id: string; kind: string; title: string; does: string | null; uses: string | null;
    role: Named | null; effort: string | null; mission: string | null;
    status: string; state: string; over: boolean; progress: string; reason: string;
    created_at: string; started_at: string | null; finished_at: string | null; made_up: boolean;
    /** Worked out from values that are nobody's own. */
    example: boolean;
  };
  made_by: { by: "code" | "model" | "both"; says: string; models: string[]; sources: string[] } | null;
  context: {
    says: string;
    window: { turn: string; model: string; used: number; of: number | null }[] | null;
    parts: { what: string; about_tokens: number }[] | null;
    entered: { label: string; lines: string[] }[];
    notes: { id: string; kind: string; text: string }[] | null;
    limits: string[] | null;
    files: { id: string; name: string | null; kind: string; model_saw: Saw }[] | null;
    holdings: { used: boolean; model_saw: Saw; turns: string[]; says: string } | null;
    offered: { id: string; title: string; kind: string; why: string | null }[] | null;
    left_out: { what: string; why: string }[];
    pages: { turn: string; at: string; says: string }[];
  };
  plan: Planned[];
  work: Turn[];
  checks: {
    says: string; proven: number | null; corrected: number | null; removed: number | null; not_checked: number | null;
    checks: Check[];
    rounds: { turn: string; found: string[]; at: string | null; repaired_by: string | null }[];
    exams: { model: string; work: string; state: string; says: string }[];
  };
  yours: Yours[];
  answer_refs: AnswerRef[];
  not_recorded: string[];
  held_back: string | null;
}

/** A model took part. Only then may anything on the page look like thinking. */
export const isThinking = (story: Story): boolean =>
  story.made_by ? story.made_by.by !== "code" : story.work.some((t) => t.kind === "model") || story.run.role !== null;
