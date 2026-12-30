// One function for each route under /api. The browser sends the sign-in cookie and, with every
// change, the Origin that web/app.py asks for, by itself: every address here is our own.
import type {
  After, Agent, Approval, Ask, Capability, Effort, File as Kept, Form, Item, Last, Models, Named, Run, RunKind, RunLine,
  Schedule, Service, Shell, Step, Task, Today, Value, Workflow,
} from "./types";
import type { Mission } from "../gym/missions";
import type { Story } from "../run/harness";
import type { Feature } from "../tour/features";
import type { ReliefData } from "../tour/field";

export interface Problem {
  /** The path of the box, such as "orders.0.stop". "" when it is about the whole. */
  field: string;
  /** The same place for a person: "orders, row 1, stop". */
  where: string;
  problem: string;
}

export class ApiError extends Error {
  constructor(
    /** 0: Finbuzz did not answer. */
    readonly status: number,
    readonly problems: Problem[],
    /** The page must offer: "I looked at every value. They are mine." */
    readonly doubt = false,
    /** The service that a person has to open first. */
    readonly opens = "",
  ) {
    super(problems.map((p) => [p.where, p.problem].filter(Boolean).join(" ")).join(". "));
  }
}

const NO_ANSWER = "Finbuzz does not answer. Is it running?";

/** Whom this page belongs to, as the first reply said it. */
let person = "";

/** Nothing that is kept here is the signed-in person's: it goes from sight first, as a reload fails
 *  with Finbuzz out of reach. */
function afresh(): void {
  document.body.textContent = "";
  sessionStorage.clear();
  location.reload();
}

/** Another tab signed out or in. The browser itself knows it, with or without Finbuzz. */
const signedIn = () => /(?:^|; )finbuzz_who=([^;]*)/.exec(document.cookie)?.[1] ?? "";
function look(): void {
  if (person && signedIn() !== person) afresh();
}
for (const when of ["focus", "pageshow"]) addEventListener(when, look);
document.addEventListener("visibilitychange", look);
// Two windows side by side: neither gets a focus when the other signs in.
setInterval(look, 1000);

async function send(path: string, more: RequestInit = {}): Promise<Response> {
  let reply: Response;
  try {
    reply = await fetch(path, { credentials: "same-origin", ...more });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError(0, [whole(NO_ANSWER)]);
  }
  const who = reply.headers.get("X-Finbuzz-Person") ?? "";
  const now = signedIn();
  if (who && ((person && who !== person) || (now && who !== now))) {
    // Another person signed in through another tab, maybe while this answer was on its way.
    afresh();
    return new Promise(() => {});
  }
  person ||= who;
  if (reply.status === 401) location.assign("/sign-in");
  if (!reply.ok) throw await refused(reply);
  return reply;
}

async function call<T>(method: string, path: string, body?: unknown, headers: Record<string, string> = {}): Promise<T> {
  const reply = await send(path, {
    method,
    ...(body === undefined ? {} : { body: JSON.stringify(body), headers: { "Content-Type": "application/json", ...headers } }),
  });
  return reply.json() as Promise<T>;
}

/** The key of each start that has no answer yet, or got it a moment ago. */
const begun = new Map<string, string>();
const TWICE_MS = 2000;

/** Starts a run. The same values sent again before the answer came, or by a double press, carry
 *  the same key, and the server gives the first run back: nothing is bought or saved twice. */
async function begin<T extends { id: string } = { id: string }>(path: string, body: unknown): Promise<T> {
  const same = path + JSON.stringify(body);
  const key = begun.get(same) ?? crypto.randomUUID();
  begun.set(same, key);
  const over = (after: number) => setTimeout(() => { if (begun.get(same) === key) begun.delete(same); }, after);
  try {
    const made = await call<T>("POST", path, body, { "Idempotency-Key": key });
    over(TWICE_MS);
    return made;
  } catch (error) {
    // Without an answer nobody knows whether it began, so the next try is the same one.
    if (error instanceof ApiError && error.status >= 400 && error.status < 500) over(0);
    throw error;
  }
}

const whole = (problem: string): Problem => ({ field: "", where: "", problem });

/** The server says what is wrong as a text, a list of texts, or a list of boxes. */
async function refused(reply: Response): Promise<ApiError> {
  const text = await reply.text();
  let detail: unknown = text;
  try {
    detail = (JSON.parse(text) as { detail?: unknown }).detail ?? text;
  } catch {
    if (text.startsWith("<")) detail = `Finbuzz answered with an error (${reply.status})`;
  }
  const doubt = isRecord(detail) && detail.doubt === true;
  if (isRecord(detail) && typeof detail.why === "string") return new ApiError(reply.status, [whole(detail.why)], false, String(detail.opens ?? ""));
  const found = isRecord(detail) && Array.isArray(detail.problems) ? detail.problems : detail;
  const problems = (Array.isArray(found) ? found : [found]).map((one): Problem =>
    isRecord(one)
      ? { field: String(one.field ?? ""), where: String(one.where ?? one.field ?? ""), problem: String(one.problem) }
      : whole(String(one)));
  return new ApiError(reply.status, problems, doubt);
}

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);

function query(given: Record<string, Value | undefined>): string {
  const kept = Object.entries(given).filter(([, v]) => v !== undefined && v !== null && v !== "");
  return kept.length ? `?${new URLSearchParams(kept.map(([k, v]) => [k, String(v)]))}` : "";
}

const id = encodeURIComponent;

export const api = {
  shell: () => call<Shell>("GET", "/api/shell"),

  services: async () => (await call<{ services: Service[] }>("GET", "/api/services")).services,
  capability: (capability: string) => call<Capability>("GET", `/api/capabilities/${id(capability)}`),
  /** Starts with exact values. For what a person typed use `submit`. */
  start: (capability: string, given: Record<string, unknown>, more: { explain?: boolean; question?: string } = {}) =>
    begin(`/api/capabilities/${id(capability)}/runs`, { given, ...more }),

  /** The boxes, filled with what the person saved or with the example. `link`: an id, a symbol or
   *  a market that came in the address (file, idea, run, note, first, second, symbol, market). */
  form: (capability: string, example = false, link: Record<string, string> = {}) =>
    call<Form>("GET", `/api/forms/${id(capability)}${query({ ...link, example: example || undefined })}`),
  /** What was typed, box by box, by `Field.path`. The server reads the figures. */
  submit: (
    capability: string, sent: Record<string, string>,
    more: { example?: boolean; mine?: boolean; explain?: boolean; question?: string } = {},
  ) => begin(`/api/forms/${id(capability)}`, { sent, ...more }),

  /** The newest saved answers, each with its age. Use `last` (lib/last.ts), which asks for a whole page at once. */
  answers: async (asks: Ask[]) => (await call<{ answers: Last[] }>("POST", "/api/answers", { asks })).answers,
  /** What the day did to what this person owns, from what is saved: it starts nothing. */
  today: () => call<Today>("GET", "/api/today"),

  ask: (question: string, more: { deep?: boolean; plain?: boolean; files?: string[] } = {}) =>
    begin("/api/runs", { question, ...more }),
  runs: async () => (await call<{ runs: RunLine[] }>("GET", "/api/runs")).runs,
  /** The newest runs of one service, however much was asked since. */
  runsFor: async (service: string) => (await call<{ runs: RunLine[] }>("GET", `/api/runs${query({ ref: service })}`)).runs,
  /** The newest runs of these kinds only: the services of a page would push the work of agents out. */
  runsOf: async (...kinds: RunKind[]) => (await call<{ runs: RunLine[] }>("GET", `/api/runs?${new URLSearchParams(kinds.map((k) => ["kind", k]))}`)).runs,
  /** How companies are called, from what is stored here: for symbols, or for what was typed. */
  names: async (symbols: string[], market = "IN") => (symbols.length ? (await call<{ names: Named[] }>("GET", `/api/names?${new URLSearchParams({ symbols: symbols.join(","), market })}`)).names : []),
  findNames: async (find: string, market = "IN") => (await call<{ names: Named[] }>("GET", `/api/names?${new URLSearchParams({ find, market })}`)).names,
  run: (run: string) => call<Run>("GET", `/api/runs/${id(run)}`),
  step: (run: string, step: number) => call<Step>("GET", `/api/runs/${id(run)}/steps/${step}`),
  /** The whole story of a run: what went along, the plan, each turn, the checks (run/harness.ts). */
  story: (run: string) => call<Story>("GET", `/api/runs/${id(run)}/harness`),
  /** Read by `useRun`, which is what a page uses. */
  eventsAddress: (run: string) => `/api/runs/${id(run)}/events`,
  steer: (run: string, wanted: "resume" | "cancel") => call<{ asked: string }>("POST", `/api/runs/${id(run)}/${wanted}`),

  gym: (task: Task) => begin("/api/gym", task),
  /** Ready jobs for the start page of the Gym, and one of them given away (gym/missions.ts). */
  missions: async () => (await call<{ missions: Mission[] }>("GET", "/api/gym/missions")).missions,
  mission: (mission: string, given: { values: Record<string, string>; task?: string }) => begin(`/api/gym/missions/${id(mission)}/runs`, given),
  agents: async () => (await call<{ agents: Agent[] }>("GET", "/api/gym/agents")).agents,
  efforts: async (agent?: string) =>
    (await call<{ efforts: Record<Effort, Record<string, number>> }>("GET", `/api/gym/efforts${query({ agent })}`)).efforts,
  mark: (run: string, good: boolean, right_answer = "") =>
    call<{ ok: boolean }>("POST", `/api/gym/${id(run)}/mark`, { good, right_answer }),

  approvals: async () => (await call<{ waiting: Approval[] }>("GET", "/api/approvals")).waiting,
  decide: (approval: string, yes: boolean) => call<{ ok: boolean }>("POST", `/api/approvals/${id(approval)}`, { yes }),

  workflows: async () => (await call<{ workflows: Workflow[] }>("GET", "/api/workflows")).workflows,
  startWorkflow: (workflow: string, given: Record<string, unknown>) =>
    begin(`/api/workflows/${id(workflow)}/runs`, { given }),
  schedules: async () => (await call<{ schedules: Schedule[] }>("GET", "/api/schedules")).schedules,
  schedule: (name: string, on: boolean, at?: string) =>
    call<{ ok: boolean }>("PUT", `/api/schedules/${id(name)}`, { on, at }),

  files: async () => (await call<{ files: Kept[] }>("GET", "/api/files")).files,
  upload: async (file: globalThis.File, more: { password?: string; modelMayRead?: boolean } = {}) => {
    const form = new FormData();
    form.set("file", file);
    if (more.password) form.set("password", more.password);
    if (more.modelMayRead) form.set("model_may_read", "on");
    return (await send("/api/files", { method: "POST", body: form })).json() as Promise<Kept>;
  },
  restsOn: (file: string) =>
    call<{ runs: number; holdings: number; changed: number; portfolios: string[] }>("GET", `/api/files/${id(file)}/left`),
  /** `along`: the runs that read it, and the holdings that came from it, go too. */
  removeFile: (file: string, along: { runs?: boolean; holdings?: boolean } = {}) =>
    call<{ deleted: string; left: { runs: string[]; holdings: number } }>(
      "DELETE", `/api/files/${id(file)}${query({ runs: along.runs || undefined, holdings: along.holdings || undefined })}`),
  whoMayRead: (file: string, wanted: Kept["privacy"]) =>
    call<{ ok: boolean }>("PUT", `/api/files/${id(file)}/privacy`, { wanted }),
  /** Where the browser saves it from. */
  fileAddress: (file: string) => `/files/${id(file)}`,

  /** The guide: every core feature with its texts, and the figures of the relief. */
  tour: async () => (await call<{ features: Feature[] }>("GET", "/api/tour")).features,
  relief: () => call<ReliefData>("GET", "/api/tour/relief"),
  /** What can follow an answer: the job for an agent and the next features, with what the person typed. */
  after: (feature: string, run: string) => call<After>("GET", `/api/tour/${id(feature)}/after${query({ run })}`),
  /** Starts the example of a feature with all it needs. 409: only a person can, and `opens` says where. */
  tryFeature: (feature: string) => begin<{ id: string; opens: string }>(`/api/tour/${id(feature)}/try`, {}),

  items: async (find: { q?: string; inventory?: string; service?: string; part?: number } = {}) =>
    (await call<{ items: Item[] }>("GET", `/api/items${query(find)}`)).items,
  item: (key: string) => call<Item>("GET", `/api/items/${id(key)}`),
  activity: async () => (await call<{ events: { action: string; subject: string; at: string }[] }>("GET", "/api/activity")).events,
  models: () => call<Models>("GET", "/api/models"),
  improve: () => call<{ changes: Record<string, unknown>[]; lessons: Record<string, unknown>[] }>("GET", "/api/improve"),

  /** Presses a button of an old page that has no route under /api yet: "/stop", "/sign-out",
   *  "/files/<id>/privacy". The old page answers with a redirect when it was done. */
  press: async (path: string, fields: Record<string, string> = {}) => {
    const reply = await send(path, { method: "POST", body: new URLSearchParams(fields) });
    // A page answers a person who is signed out with the sign-in page. Then nothing was done.
    if (path !== "/sign-out" && new URL(reply.url).pathname === "/sign-in") {
      location.assign("/sign-in");
      throw new ApiError(401, [whole("Nothing was done, because you are signed out. Sign in and press again")]);
    }
  },
};
