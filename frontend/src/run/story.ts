// The saved steps of a run in plain words: one line for each, what came of it, and what happened
// inside it. Everything here is read from the record; nothing is worked out or guessed.
import type { Answer, Run, SourceRef, Step } from "../api/types";
import { figure } from "../lib/figures";
import { modelName } from "../lib/models";

type Held = Record<string, unknown>;

/** One result as the Gym keeps it: the service's own answer, with its name in the run. */
export interface Kept {
  ref: string;
  uses: string;
  title: string;
  answer: Answer;
}

export interface Line {
  /** The step, or undefined while something still works on it. */
  step: Step | undefined;
  key: string;
  /** "bare": it was done, but the record no longer says, or may not say here, what came of it. */
  state: "done" | "failed" | "refused" | "skipped" | "bare" | "now";
  /** Which agent, when it is not the one that leads. */
  who: string;
  what: string;
  /** Words of a model, shown as such. */
  words: string;
  /** What came of it, in one sentence. */
  came: string;
  ref: string;
  kept: Kept | undefined;
  /** The person was asked, and said yes. */
  approved: boolean;
  inside: Line[];
}

export const held = (v: unknown): Held => (typeof v === "object" && v !== null && !Array.isArray(v) ? (v as Held) : {});
const list = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);
const text = (v: unknown): string => (typeof v === "string" ? v : typeof v === "number" ? String(v) : "");
const capital = (t: string) => (t ? t[0]!.toUpperCase() + t.slice(1) : "");
const NO = "the user said no";

/** The values a model gave to a tool. They come as text, sometimes with JSON inside JSON. */
export function argumentsOf(step: Step): Held {
  const read = (v: unknown): unknown => {
    if (typeof v !== "string") return v;
    try { return JSON.parse(v) as unknown; } catch { return { "not readable": v }; }
  };
  const given = held(read(step.request.arguments));
  return typeof given.values === "string" ? { ...given, values: read(given.values) } : given;
}

/** Where a step belongs: `turn:3:do:0:step:1:prices` happened inside `turn:3:do:0`. */
function place(rest: string, flow: ReadonlySet<string>): { own: string; inner: string } | null {
  const action = /^(turn:\d+:do:\d+):(.+)$/.exec(rest);
  if (action) return { own: action[1]!, inner: action[2]!.startsWith("h:") ? "h:" : "" };
  const asked = /^ask:([^:]+):/.exec(rest);
  if (asked && flow.has(asked[1]!)) return { own: `flow:${asked[1]}`, inner: "" };
  const step = /^([^:]+):.+$/.exec(rest);
  return step && flow.has(step[1]!) ? { own: `flow:${step[1]}`, inner: "" } : null;
}

export interface Names {
  services?: ReadonlyMap<string, string>;
  agents?: ReadonlyMap<string, string>;
}

/** Every line in its order. What is not saved yet, but has something inside it, is at work now. */
export function storyOf(run: Pick<Run, "steps" | "kind" | "input" | "status">, names: Names = {}): Line[] {
  const flow = new Set(run.kind === "workflow" ? flowOf(run).map((s) => s.id) : []);
  const lines = level(run.steps, "", { names, flow, open: ["queued", "running", "paused"].includes(run.status), leads: text(held(run.input.given).agent) });
  fillSlots(lines);
  return lines;
}

/** The place where a model puts a figure of a result: {{r3.1}} is the second fact of r3
 *  (gym/results.py SLOT). */
export const SLOT = /\{\{\s*([a-z0-9.]*r\d+[a-z]?)\.(\d+)\s*\}\}/g;

/** The figure that stands in a slot, as it is shown. "" when the record does not say. */
export function slotValue(kept: ReadonlyMap<string, Kept>, ref: string, number: string): string {
  const fact = kept.get(ref)?.answer.facts[Number(number)];
  return fact ? figure(fact.value, fact.unit) : "";
}

export const keptOf = (lines: Line[]): Map<string, Kept> => new Map(flat(lines).flatMap((l) => (l.kept ? [[l.ref, l.kept] as const] : [])));

/** A sum reads with its figures, not with the names of their places. */
function fillSlots(lines: Line[]): void {
  const kept = keptOf(lines);
  for (const line of flat(lines)) {
    if (line.step?.name === "calculate") line.what = line.what.replace(SLOT, (_, ref: string, n: string) => slotValue(kept, ref, n) || `a figure of ${ref}`);
  }
}

export interface Planned { id: string; uses: string; says: string }

/** The steps of a workflow, which are saved with its run. */
export function flowOf(run: Pick<Run, "input">): Planned[] {
  return list(held(run.input.workflow).steps).map(held).map((s) => ({ id: text(s.id), uses: text(s.uses), says: text(s.says) }));
}

interface About { names: Names; flow: ReadonlySet<string>; open: boolean; leads: string }

function level(steps: Step[], prefix: string, about: About): Line[] {
  const groups = new Map<string, { step?: Step; inner: string; inside: Step[]; at: number }>();
  for (const step of steps) {
    const rest = step.key.slice(prefix.length);
    const to = place(rest, prefix ? new Set() : about.flow);
    const own = to?.own ?? rest;
    const group = groups.get(own) ?? { inner: "", inside: [], at: step.id };
    if (to) { group.inside.push(step); group.inner ||= to.inner; } else { group.step = step; group.at = step.id; }
    groups.set(own, group);
  }
  const all = [...groups].sort(([, a], [, b]) => a.at - b.at);
  // What is still at work stands at the end.
  const ordered = [...all.filter(([, g]) => g.step), ...all.filter(([, g]) => !g.step)];
  const lastModel = ordered.findLast(([, g]) => g.step?.kind === "model")?.[1].step;
  return ordered.map(([own, group]) => {
    const inside = level(group.inside, `${prefix}${own}:${group.inner}`, about);
    const line = group.step ? told(group.step, about, group.step === lastModel) : waiting(own, about);
    const approved = !!group.step && line.state === "done" && group.inside.some((s) => s.name === "asked you");
    return { ...line, inside, approved };
  });
}

const blank = { who: "", words: "", came: "", ref: "", kept: undefined, approved: false, inside: [] as Line[] };

function waiting(key: string, about: About): Line {
  const flow = /^flow:(.+)$/.exec(key)?.[1];
  // A run that was stopped or failed works on nothing any more.
  return { ...blank, step: undefined, key, state: about.open ? "now" : "skipped", what: flow ? spoken(flow) : about.open ? "At work" : "Not finished" };
}

const spoken = (name: string) => capital(name.replaceAll("_", " ").replaceAll("-", " "));

function told(step: Step, about: About, isLast: boolean): Line {
  const base = { ...blank, step, key: step.key, state: "done" as const };
  if (step.kind === "failure") return { ...base, state: "failed", what: `${modelName(step.name)} did not answer`, came: capital(text(step.response.detail)) };
  if (step.kind === "model") return { ...base, ...model(step, isLast, about.open) };
  if (step.kind === "memory") return { ...base, ...memory(step) };
  if (step.kind === "check") return { ...base, ...check(step) };
  if (step.key.startsWith("flow:")) return { ...base, ...flowStep(step, about) };
  return { ...base, ...tool(step, about) };
}

/** What a model wrote as an answer in this step: "" when it only chose what to do. */
export function answerIn(step: Step): string {
  const data = step.response.data;
  if (data) return text(held(data).answer);
  return list(step.response.tool_calls).length ? "" : text(step.response.text);
}

function model(step: Step, isLast: boolean, open: boolean): Partial<Line> & { what: string } {
  const { data, text: words, ...more } = step.response;
  // Emptied after a day, or for somebody who may not read it: that says nothing about the model.
  if (!data && !text(words) && !Object.keys(more).length) return { what: `${step.name} was asked`, state: "bare" };
  const thought = text(held(step.response.data).thought);
  if (answerIn(step)) {
    if (isLast) return { what: open ? "Wrote an answer" : "Wrote the answer", came: open ? "Its numbers are looked over now." : "" };
    return { what: "Wrote a draft and went on", came: "The draft is not the answer." };
  }
  return thought ? { what: "", words: thought } : { what: isLast && !open && !list(step.response.tool_calls).length ? "Gave no answer" : "Chose what to do next" };
}

function memory(step: Step): Partial<Line> & { what: string } {
  if (step.name !== "your notes") return { what: "Put the work so far on one page", came: "So the next model call stays short." };
  const went = list(step.response.notes).length, left = list(step.response.left_out).length;
  if (!Object.keys(step.response).length) return { what: "Looked through your notes", state: "bare" };
  const many = (n: number) => (n === 1 ? "1 note" : `${n} notes`);
  return {
    what: "Looked through your notes",
    came: [went ? `${many(went)} went along.` : "None went along.", left ? `${many(left)} fitted too and ${left === 1 ? "was" : "were"} left out.` : ""].filter(Boolean).join(" "),
  };
}

function check(step: Step): Partial<Line> & { what: string } {
  if (step.name === "asked you") return { what: "Asked for your yes" };
  if (step.name === "numbers have proof") {
    const bad = list(step.response.unproven).map(text);
    return "unproven" in step.response
      ? { what: "Looked for the proof of every number", came: bad.length ? `No proof for ${bad.join(", ")}.` : "Each one that was looked at has it. Whole numbers up to 10 are not looked at." }
      : { what: "Looked for the proof of every number", state: "bare" };
  }
  return { what: spoken(step.name), came: capital(text(step.response.why)) };
}

function flowStep(step: Step, about: About): Partial<Line> & { what: string } {
  const uses = text(step.request.uses), status = text(step.response.status);
  const title = text(step.response.title) || about.names.services?.get(uses) || (uses === "approve" ? "Your decision" : spoken(step.name));
  const reason = capital(text(step.response.reason)), answer = step.response.answer;
  if (!status) return { what: title, state: "bare" };
  if (status === "failed" && text(step.response.reason) === "you said no") return { what: `You said no to “${title}”`, state: "refused", came: "It was not done." };
  if (status === "failed") return { what: title, state: "failed", came: reason };
  if (status === "skipped") return { what: title, state: "skipped", came: `Left out: ${text(step.response.reason)}` };
  if (!answer) return { what: title };
  const headline = text(held(answer).headline);
  return "facts" in held(answer)
    ? { what: title, came: headline, kept: { ref: "", uses, title, answer: whole(answer, step.response.sources) } }
    : { what: title, came: headline };
}

/** The sources stand beside the answer in the record. */
function whole(answer: unknown, sources: unknown): Answer {
  const lists = { facts: [], tables: [], charts: [], notes: [], files: [], data: {} };
  return { ...lists, ...held(answer), sources: list(sources) as SourceRef[] } as unknown as Answer;
}

const TOOLS = ["find", "open", "use", "calculate", "decide", "helper", "program"];

function tool(step: Step, about: About): Partial<Line> & { what: string } {
  const agent = text(step.request.agent);
  const who = agent && agent !== about.leads ? about.names.agents?.get(agent) ?? spoken(agent) : "";
  // A question without the Gym saves the reply itself; the Gym saves what it told the model.
  const reply = "told" in step.response ? held(step.response.told) : step.response;
  const name = step.name, given = argumentsOf(step);
  // The record of somebody who is not the founder holds no words.
  if (!TOOLS.includes(name)) return { who, what: spoken(name) };
  const title = (id: string) => about.names.services?.get(id) ?? id;
  if (!Object.keys(step.response).length) return { who, what: { find: "Looked for a service", open: "Read about a service", use: "Used a service", calculate: "Worked something out", decide: "Settled on something", helper: "Gave a part of the task to a helper", program: "Ran a small program" }[name as "find"], state: "bare" };
  const result = list(step.response.results).map(held).find((k) => name !== "helper" && name !== "program" && k.ref);
  const kept = result && { ref: text(result.ref), uses: text(result.uses), title: text(result.title), answer: whole(result.answer, result.sources) };
  const more = { who, ref: kept?.ref ?? (name === "calculate" ? refOf(step.key) : ""), kept };
  const what = {
    find: () => (given.words ? `Looked for “${text(given.words)}”` : "Looked for a service"),
    open: () => (given.name ? `Read about ${title(text(given.name))}` : "Read about a service"),
    use: () => kept?.title ?? (given.name ? title(text(given.name)) : "Used a service"),
    calculate: () => (given.expression ? `Worked out ${text(given.expression)}` : "Worked something out"),
    decide: () => "Settled on this",
    helper: () => `Gave a part of the task to ${about.names.agents?.get(text(reply.agent)) ?? (text(reply.agent) ? spoken(text(reply.agent)) : "a helper")}`,
    program: () => "Ran a small program",
  }[name as "find"]();
  if (text(reply.error) === NO) return { ...more, what: `You said no to “${what}”`, state: "refused", came: "It was not done." };
  // What a service could not give is kept beside a reply that tells the model less.
  const left = text(step.response.left);
  if (reply.error || (left && !list(step.response.results).length)) return { ...more, what, state: "failed", came: reasonOf(left || text(reply.error), what) };
  const came = {
    find: () => { const n = list(reply.found).length; return n ? `${n === 1 ? "1 fits" : `${n} fit`}: ${list(reply.found).slice(0, 3).map((f) => title(text(held(f).name))).join(", ")}${n > 3 ? " …" : ""}` : ""; },
    open: () => "",
    use: () => kept?.answer.headline ?? "",
    calculate: () => (kept ? figure(kept.answer.facts[0]?.value) : reply.result !== undefined ? `= ${figure(Number(reply.result), "x").replace(/ x$/, "")}` : ""),
    decide: () => "",
    helper: () => (list(reply.results).length ? `Came back with ${list(reply.results).length === 1 ? "1 result" : `${list(reply.results).length} results`}.` : "Came back."),
    program: () => "",
  }[name as "find"]();
  return { ...more, what, came, words: name === "decide" ? [given.what, given.why].map(text).filter(Boolean).join(". ") : "" };
}

/** The server puts the name of the service before the reason, sometimes twice. It stands above. */
function reasonOf(reason: string, title: string): string {
  let rest = reason;
  while (rest.startsWith(`${title}: `)) rest = rest.slice(title.length + 2);
  return capital(rest);
}

/** `turn:5:do:1` is r5b, as gym/desk.py names it. */
export function refOf(key: string): string {
  const at = /^turn:(\d+):do:(\d+)$/.exec(key);
  return at ? `r${at[1]}${at[2] === "0" ? "" : "abcdefgh"[Number(at[2])] ?? ""}` : "";
}

/** Every line, also those inside others. */
export const flat = (lines: Line[]): Line[] => lines.flatMap((l) => [l, ...flat(l.inside)]);

/** How long it took. */
export function took(ms: number): string {
  if (ms < 100) return "under 0.1 s";
  const seconds = ms / 1000;
  if (seconds < 10) return `${seconds.toFixed(1)} s`;
  return seconds < 90 ? `${Math.round(seconds)} s` : `${Math.floor(seconds / 60)} min ${Math.round(seconds % 60)} s`;
}

/** The words a model is writing now, when they are new. The server keeps the last ones until the
 *  run ends, so words that a saved step holds already are old. A form in JSON is no text. */
export function writing(now: string, steps: Step[]): string {
  const words = now.trim();
  if (!words || /^[{[]\s*"/.test(words) || words === "{" || words === "[") return "";
  const last = steps.findLast((s) => s.kind === "model")?.response;
  const kept = last ? [text(last.text), text(held(last.data).thought), text(held(last.data).answer)] : [];
  return kept.some((k) => k.trim().startsWith(words)) ? "" : words.replace(/\{\{\s*[^{}]*\}\}/g, "[filled in later]").replace(/\{\{[^{}]*$/, "");
}
