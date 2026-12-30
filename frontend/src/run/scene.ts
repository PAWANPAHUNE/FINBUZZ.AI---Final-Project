// What a run looks like at any moment of it. Read from the saved story and nothing else: no step,
// no line and no time is added here. The same function serves a run that goes on, one that is over
// and a replay, so all three look alike.
import type { CoreState } from "../metal/pose";
import type { AnswerRef, Planned, Story, Turn, Yours } from "./harness";

export type StageName = "context" | "plan" | "work" | "checks" | "yours" | "answer";
export type PlaceKind = "finder" | "service" | "sum" | "program" | "source" | "agent" | "yours";
export interface Place { id: string; kind: PlaceKind; name: string }

/** One way of the work: from the Core or a helper to a place, and what it brought back. */
export interface Trip {
  id: string;
  turn: string;
  from: string;
  to: string;
  /** The sources that stand behind the service. */
  behind: string[];
  /** "closed": figures came, and no model saw them. */
  brings: "figures" | "closed" | "words" | "nothing";
}

export interface Scene {
  core: CoreState;
  stage: StageName;
  over: boolean;
  /** What the words are about: what is at work, or was last. */
  turn: Turn | null;
  done: ReadonlySet<string>;
  going: ReadonlySet<string>;
  next: ReadonlySet<string>;
  /** An answer is being checked. `found`: the figures without proof. */
  check: { found: string[] } | null;
  asks: Yours | null;
  /** What the person said last. */
  said: Yours | null;
  tokens: number;
}

export const FINDER: Place = { id: "finder", kind: "finder", name: "All services" };
const SUM: Place = { id: "sum", kind: "sum", name: "Calculator" };
const PROGRAM: Place = { id: "program", kind: "program", name: "Its own program" };
const NOTES: Place = { id: "yours:notes", kind: "yours", name: "Your notes" };
const OWNED: Place = { id: "yours:owned", kind: "yours", name: "What you own" };
const YOU = "You", MEMORY = "memory";
const WHOLE = /^Is everything there/, NONE = /^There is no answer/;

const ms = (at: string) => new Date(at).valueOf();

/** A single service is the whole run: it stands in the middle, and its steps go out from it. */
export function rootOf(s: Story): Turn | undefined {
  return s.run.role ? undefined : s.work.find((t) => !t.parent && t.kind === "service" && t.uses !== null && t.uses === s.run.uses);
}

export const hasAnswer = (s: Story): boolean => s.run.status === "done" && !NONE.test(s.made_by?.says ?? "");
export const isWhole = (s: Story): boolean => !s.checks.checks.some((c) => WHOLE.test(c.name) && c.result === "found");

// ---------- Where the work went ----------

const isTold = (name: string) => name !== YOU;
export const isBehind = (p: Place) => p.kind === "source" || p.kind === "yours";
/** A helper keeps the place of its part of the plan, also before it begins. */
export function agentOf(s: Story, t: Turn | null, part: Planned | undefined = s.plan.find((p) => t !== null && p.turn === t.id)): Place {
  return { id: `agent:${part?.id ?? t?.id}`, kind: "agent", name: part?.who?.name ?? t?.agent?.name ?? "Specialist" };
}

function waysOf(s: Story): { trips: Trip[]; places: Place[] } {
  const known = new Map(s.work.map((t) => [t.id, t])), root = rootOf(s);
  const places = new Map<string, Place>(), trips: Trip[] = [];
  const put = (p: Place) => { if (!places.has(p.id)) places.set(p.id, p); return p.id; };
  const source = (name: string) => put({ id: `source:${name}`, kind: "source", name });
  const placeOf = (t: Turn): Place => ({ id: `service:${t.uses ?? t.title}`, kind: "service", name: t.title });
  const from = (t: Turn): string => {
    for (let up = known.get(t.parent ?? ""); up; up = known.get(up.parent ?? "")) {
      if (up.kind === "helper") return agentOf(s, up).id;
      if (up.kind === "service" && up !== root) return placeOf(up).id;
    }
    return "core";
  };
  const owned = new Set(s.context.holdings?.turns);

  for (const t of s.work) {
    if (t === root || t.kind === "model" || t.kind === "decision" || t.kind === "code" || t.state === "skipped") continue;
    const failed = t.state === "failed" || t.state === "refused";
    const go = (to: string, behind: string[] = [], brings: Trip["brings"] = failed ? "nothing" : t.model_saw === "places" ? "closed" : "figures") =>
      trips.push({ id: `${t.id}>${to}`, turn: t.id, from: from(t), to, behind, brings });
    const names = [...new Set(t.sources.map((x) => x.name))].filter(isTold);
    if (t.kind === "search") go(put(FINDER), [], failed ? "nothing" : "words");
    else if (t.kind === "sum") go(put(SUM));
    else if (t.kind === "program") go(put(PROGRAM));
    else if (t.kind === "helper") go(put(agentOf(s, t)), [], failed ? "nothing" : "words");
    else if (t.kind === "service") { const to = put(placeOf(t)); go(to, names.map(source)); }
    else if (t.id === MEMORY || t.id.endsWith(`:${MEMORY}`)) {
      if (s.context.notes?.length) go(put(NOTES), [], "words");
      go(put(FINDER), [], "words");
    } else {
      if (owned.has(t.id)) go(put(OWNED));
      for (const name of names) go(source(name));
    }
  }
  if (root) {
    // Sources that no step of its own names are still the sources of this service.
    for (const name of new Set(root.sources.map((x) => x.name))) {
      if (isTold(name) && !places.has(`source:${name}`)) trips.push({ id: `${root.id}>source:${name}`, turn: root.id, from: "core", to: source(name), behind: [], brings: root.state === "failed" ? "nothing" : "figures" });
    }
  }
  return { trips, places: [...places.values()] };
}

export const placesOf = (s: Story): Place[] => waysOf(s).places;
export const tripsOf = (s: Story): Trip[] => waysOf(s).trips;

/** What a place gave in all, in two or three words. `turns`: those of it that ended. */
export function gaveOf(s: Story, place: Place, turns: ReadonlySet<string>): string {
  const work = tripsOf(s).filter((t) => t.to === place.id && turns.has(t.turn)), came = work.map((t) => s.work.find((w) => w.id === t.turn)?.came ?? "");
  if (!work.length || isBehind(place)) return "";
  if (work.every((t) => t.brings === "nothing")) return "No result";
  const figures = came.reduce((sum, c) => sum + Number(/^(\d+) figures?\b/.exec(c)?.[1] ?? 0), 0);
  if (figures) return many(figures, "figure");
  return place.kind === "finder" || work.length > 1 ? `Asked ${work.length === 1 ? "once" : `${work.length} times`}` : "";
}

/** From a figure of the answer back to where it came from. */
export function traceOf(s: Story, figure: AnswerRef): { turns: string[]; places: string[] } {
  const turns = figure.turns.slice(0, 1), trips = tripsOf(s).filter((t) => turns.includes(t.turn));
  return { turns, places: [...new Set(trips.flatMap((t) => [t.to, ...t.behind]))] };
}

/** The name of a figure as a person reads it. One that stands in a table is saved with all its columns. */
export function nameOf(label: string | null): string {
  if (!label || label === "The result in one sentence") return "";
  return /^First (?:\S+ )?rows? of “([^”]+)”/.exec(label)?.[1] ?? label;
}

// ---------- The time ----------

export interface Span { from: number; long: number }
interface Timed { turn: Turn; begin: number; end: number }

export function timeOf(s: Story): Span {
  const begins = s.work.filter((t) => t.at).map((t) => ms(t.at!) - (t.ms ?? 0));
  const from = s.run.started_at ? ms(s.run.started_at) : begins.length ? Math.min(...begins) : ms(s.run.finished_at ?? s.run.created_at);
  const ends = [...s.work.filter((t) => t.at).map((t) => ms(t.at!)), ...s.yours.flatMap((y) => [y.asked_at, y.decided_at]).filter((x) => x !== null).map(ms)];
  return { from, long: Math.max(0, (s.run.finished_at ? ms(s.run.finished_at) : Math.max(from, ...ends)) - from) };
}

/** A turn that ended after its run did (somebody stopped it) ends with the run. */
export function timedOf(s: Story, { from, long } = timeOf(s)): Timed[] {
  return s.work.filter((t) => t.at).map((turn) => {
    const end = Math.max(0, ms(turn.at!) - from), within = (t: number) => (s.run.over ? Math.min(long, t) : t);
    return { turn, begin: within(Math.max(0, end - (turn.ms ?? 0))), end: within(end) };
  });
}

/** Every moment at which something changes, in ms from the start. */
export function momentsOf(s: Story): number[] {
  const span = timeOf(s), all = [0, span.long];
  for (const t of timedOf(s, span)) all.push(t.begin, t.end);
  for (const at of [...s.yours.flatMap((y) => [y.asked_at, y.decided_at]), ...s.checks.checks.map((c) => c.at), ...s.context.pages.map((p) => p.at)]) if (at) all.push(ms(at) - span.from);
  return [...new Set(all.map((t) => Math.min(span.long, Math.max(0, t))))].sort((a, b) => a - b);
}

// ---------- One moment ----------

export function sceneAt(s: Story, t: number): Scene {
  const span = timeOf(s), root = rootOf(s), over = s.run.over && t >= span.long;
  const timed = timedOf(s, span).filter((x) => x.turn !== root);
  const done = new Set<string>(), going = new Set<string>();
  let last: Timed | undefined, works: Timed | undefined;
  for (const x of timed) {
    if (over || x.end <= t) { done.add(x.turn.id); if (!last || x.end >= last.end) last = x; }
    else if (x.begin <= t) { going.add(x.turn.id); if (!works || x.begin >= works.begin) works = x; }
  }
  if (over && root) done.add(root.id);
  const turn = works?.turn ?? last?.turn ?? (over ? root : undefined) ?? null;
  const asks = over ? null : s.yours.find((y) => ms(y.asked_at) - span.from <= t && (!y.decided_at || t < ms(y.decided_at) - span.from)) ?? null;
  const said = s.yours.findLast((y) => y.state !== "waiting" && (over || (y.decided_at !== null && ms(y.decided_at) - span.from <= t))) ?? null;
  const round = last && s.checks.rounds.find((r) => r.turn === last.turn.id);
  const left = timed.some((x) => x.begin > t);
  const check = over || works || asks || !last ? null : round ? { found: round.found } : !left && last.turn.kind === "model" && !root ? { found: [] } : null;
  return scene(s, { over, turn, done, going, next: new Set(), check, asks, said, tokens: tokensOf(timed, done) });
}

/** A run that goes on, as the server says it stands. */
export function sceneNow(s: Story): Scene {
  if (s.run.over) return sceneAt(s, timeOf(s).long);
  const root = rootOf(s), work = s.work.filter((t) => t !== root);
  const by = (state: Turn["state"]) => work.filter((t) => t.state === state);
  const ended = work.filter((t) => t.at), waits = s.run.status === "paused";
  const going = waits ? [] : by("now"), last = ended.at(-1), round = last && s.checks.rounds.find((r) => r.turn === last.id);
  const asks = s.yours.find((y) => y.state === "waiting") ?? null;
  const check = !waits && !going.length && round ? { found: round.found } : null;
  const inner = going.findLast((t) => t.kind !== "helper") ?? going.at(-1);
  return scene(s, {
    over: false, turn: inner ?? last ?? (root && s.run.status === "running" ? root : null), done: new Set(ended.map((t) => t.id)), going: new Set(going.map((t) => t.id)), next: new Set(by("next").map((t) => t.id)),
    check, asks, said: s.yours.findLast((y) => y.state !== "waiting") ?? null, tokens: tokensOf(ended.map((turn) => ({ turn, begin: 0, end: 0 })), new Set(ended.map((t) => t.id))),
  });
}

function scene(s: Story, at: Omit<Scene, "core" | "stage">): Scene {
  const going = s.work.filter((t) => at.going.has(t.id)), begun = [...going, ...s.work.filter((t) => at.done.has(t.id))];
  const isMemory = (t: Turn) => t.id === MEMORY;
  const core: CoreState = at.over ? (hasAnswer(s) ? "done" : "refused")
    : at.asks ? "waits" : at.check ? "checks"
      : going.some((t) => t.kind === "model") ? "thinks"
        : going.length || (rootOf(s) && !["queued", "paused"].includes(s.run.status)) ? "reaches" : "rests";
  const stage: StageName = at.over ? "answer" : at.asks ? "yours" : at.check ? "checks" : begun.some((t) => !isMemory(t)) || (rootOf(s) && core === "reaches") ? "work" : "context";
  return { core, stage, ...at };
}

const tokensOf = (timed: Timed[], done: ReadonlySet<string>) =>
  timed.reduce((sum, { turn }) => sum + (turn.tokens && done.has(turn.id) ? turn.tokens.read + turn.tokens.written : 0), 0);

// ---------- The six stages in words ----------

export interface Stage { id: StageName; name: string; state: "ahead" | "now" | "past" | "none" | "failed"; fact: string }
export const STAGES: Record<StageName, string> = { context: "Context", plan: "Plan", work: "Work", checks: "Checks", yours: "Your yes", answer: "Answer" };

export const many = (n: number, one: string, more = `${one}s`) => `${n.toLocaleString("en-IN")} ${n === 1 ? one : more}`;
const capital = (t: string) => (t ? t[0]!.toUpperCase() + t.slice(1) : t);

export function stagesOf(s: Story, at: Scene): Stage[] {
  const isPast = { context: at.stage !== "context", plan: s.plan.some((p) => p.turn && (at.done.has(p.turn) || at.going.has(p.turn))) };
  const nothing = at.over && !hasAnswer(s) && !s.work.some((t) => t.state === "done");
  const stage = (id: StageName, state: Stage["state"], fact: string): Stage => ({ id, name: STAGES[id], state: at.stage === id && !at.over ? "now" : state, fact });
  const all = [
    stage("context", isPast.context ? "past" : "ahead", wentAlong(s)),
    s.plan.length ? stage("plan", isPast.plan || at.over ? "past" : "ahead", many(s.plan.length, "part")) : stage("plan", "none", s.run.role ? "Step by step" : "Not needed"),
    nothing ? stage("work", "none", "Nothing was done") : stage("work", at.over || (isPast.context && at.done.size + at.going.size > 0) ? "past" : "ahead", workOf(s, at)),
    checksOf(s, at, stage),
    yoursOf(at, stage),
    !at.over ? stage("answer", "ahead", "") : hasAnswer(s) ? stage("answer", "past", isWhole(s) ? "Ready" : "Ready, with a gap") : stage("answer", "failed", s.run.status === "cancelled" ? "Stopped" : "No answer"),
  ];
  // A single service plans nothing and seldom asks: a stage that it does not have is not shown as missing.
  return s.run.role ? all : all.filter((x) => x.id === "plan" ? s.plan.length > 0 : x.id !== "yours" || at.asks || at.said);
}

type Make = (id: StageName, state: Stage["state"], fact: string) => Stage;

/** What went along, in at most two words of it. */
function wentAlong({ context: c, run }: Story): string {
  const parts = [
    c.notes?.length && many(c.notes.length, "note"), c.limits?.length && many(c.limits.length, "limit"), c.files?.length && many(c.files.length, "file"), c.holdings?.used && "what you own",
  ].filter((p): p is string => !!p);
  if (parts.length) return capital(parts.slice(0, 2).join(", "));
  if (c.offered?.length) return `${many(c.offered.length, "service")} offered`;
  return c.entered.length ? "What you entered" : run.role ? "Your words" : "Nothing of yours";
}

function workOf(s: Story, at: Scene): string {
  const root = rootOf(s), begun = s.work.filter((t) => t !== root && (at.done.has(t.id) || at.going.has(t.id)));
  const thoughts = begun.filter((t) => t.kind === "model" && at.done.has(t.id)).length;
  const services = new Set(begun.filter((t) => t.kind === "service").map((t) => t.uses ?? t.title)).size, helpers = begun.filter((t) => t.kind === "helper").length;
  if (thoughts) return [many(thoughts, "thought"), helpers ? many(helpers, "helper") : services && many(services, "service")].filter(Boolean).join(", ");
  return begun.length ? `${many(begun.length, "step")} by code` : at.over && root ? "By code" : "";
}

function checksOf(s: Story, at: Scene, stage: Make): Stage {
  const c = s.checks;
  if (!at.over) {
    const back = c.rounds.filter((r) => at.done.has(r.turn)).length;
    return back ? stage("checks", "past", `${back} sent back`) : stage("checks", "ahead", "");
  }
  if (!hasAnswer(s)) return stage("checks", "none", "Nothing to check");
  if (s.made_by?.by === "code") {
    const passed = c.checks.filter((x) => x.result === "passed").length;
    return stage("checks", "past", passed ? `${passed} passed` : "By code");
  }
  if (c.proven === null) return stage("checks", "none", "Not counted");
  const more = c.removed ? `${c.removed} taken out` : c.not_checked ? `${c.not_checked} not checked` : c.corrected ? `${c.corrected} put right` : "";
  if (!more && !c.proven) return stage("checks", "past", "No figure in it");
  return stage("checks", "past", more ? `${c.proven} proven, ${more}` : `${many(c.proven, "figure")} proven`);
}

function yoursOf(at: Scene, stage: Make): Stage {
  if (at.asks) return stage("yours", "now", "Waits for you");
  if (at.said) return stage("yours", "past", { yes: "You said yes", no: "You said no", waiting: "", "too old": "Nobody answered" }[at.said.state]);
  return at.over ? stage("yours", "none", "Nothing to decide") : stage("yours", "ahead", "");
}
