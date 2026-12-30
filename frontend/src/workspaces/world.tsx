// For the tests of the workspaces only: the server as they see it.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, vi } from "vitest";
import type { Ask, Run, RunLine, Value } from "../api/types";
import { forget } from "./asked";
import type { Place } from "./types";

/** A record that was written after an answer makes it old, as web/fresh.py says. */
function changed(run: Run): string {
  const all = [...world.runs.values()], writes = world.services.filter((s) => s.writes).map((s) => s.id);
  return all.slice(all.findIndex((r) => r.id === run.id) + 1).some((r) => writes.includes(r.ref) && r.result) ? "A record of yours that belongs to this changed after it." : "";
}

/** A Finbuzz that answers from a list. `work` says how a run that was started ends. */
export const world = {
  services: [] as { id: string; title: string; writes: boolean; fields: { name: string; usual: unknown }[] }[],
  runs: new Map<string, Run>(),
  recent: [] as RunLine[],
  /** What the other addresses say. */
  pages: {} as Record<string, unknown>,
  /** The status with which a plain form is answered. */
  press: 200,
  pressed: [] as [string, string][],
  started: [] as { capability: string; given: Record<string, unknown> }[],
  refuse: {} as Record<string, [number, string]>,
  /** Every request for saved answers, with what was asked in it. */
  asked: [] as Ask[][],
  /** Why a saved answer no longer holds. "" while it does. */
  old: changed,
  hold: new Set<string>(),
  work: (_capability: string, _given: Record<string, unknown>): Partial<Run> => ({}),
};

/** The newest saved answers, by the same rules as web/answers.py: never another's values, never an
 *  example, and with `renew` a new run where the old answer no longer holds. */
function lasts({ asks }: { asks: Ask[] }) {
  world.asked.push(asks);
  return asks.map(({ capability, given, any_values, renew }) => {
    const fields = world.services.find((s) => s.id === capability)?.fields ?? [], usual = Object.fromEntries(fields.map((f) => [f.name, f.usual]));
    const all = (g: object) => JSON.stringify(Object.entries({ ...usual, ...g }).filter(([, v]) => v != null).sort());
    const mine = [...world.runs.values()].filter((r) => r.ref === capability && !r.title.startsWith("Example: ") && (any_values || all(r.input.given as object) === all(given)))
      .map((r, n) => ({ r, n })).sort((a, b) => Date.parse(b.r.created_at) - Date.parse(a.r.created_at) || b.n - a.n).map(({ r }) => r);
    const works = (r: Run) => world.hold.has(r.ref) || r.status === "running", over = mine.filter((r) => !works(r));
    const run = over.find((r) => r.result) ?? over[0] ?? null, why = run && world.old(run);
    let renewing = mine.find(works)?.id ?? null;
    if (renew && why && !renewing) renewing = begin(capability, given);
    return { capability, state: run ? (run.result ? "there" : "no_answer") : "none", run: run && { ...run, steps: [] }, day: null, made_at: run?.finished_at ?? null, outdated: why ? { code: "new_day", why, since: null } : null, renewing, last_try: null };
  });
}
function begin(capability: string, given: Record<string, unknown>): string {
  world.started.push({ capability, given });
  const run = `run-${world.started.length}`;
  world.runs.set(run, made(run, capability, given, new Date().toISOString(), world.work(capability, given)));
  return run;
}

const payload = (headline: string, more: object = {}) => ({ headline, facts: [], tables: [], charts: [], notes: [], files: [], data: {}, ...more });
export const answered = (headline: string, more: object = {}, about: object = {}): Partial<Run> => ({
  status: "done", state: "Done",
  result: { status: "ok", reason_code: "", provenance_kind: "byok", market: "IN", output_class: "calculation", sources: [], as_of: "2026-12-24T00:00:00Z", payload: payload(headline, more), ...about } as unknown as Run["result"],
});
const blank = { kind: "service", status: "running", state: "Working", reason: "", reason_code: "", progress: "", steps: [], result: null, title: "" };
export const made = (id: string, ref: string, given: object, at: string, more: Partial<Run>): Run =>
  ({ ...blank, id, ref, input: { given }, created_at: at, finished_at: at, ...more }) as unknown as Run;

beforeEach(() => {
  Object.assign(world, { services: [], runs: new Map(), recent: [], started: [], asked: [], old: changed, refuse: {}, pages: {}, press: 200, pressed: [], hold: new Set(), work: () => answered("Fine.") });
  forget();
  sessionStorage.clear();
  const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
  vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
    if (path === "/api/services") return reply({ services: [{ name: "All", capabilities: world.services }] });
    if (path === "/api/runs") return reply({ runs: world.recent });
    if (path === "/api/answers") return reply({ answers: lasts(JSON.parse(init!.body as string) as { asks: Ask[] }) });
    if (init?.body instanceof URLSearchParams) {
      world.pressed.push([path, init.body.toString()]);
      return Object.defineProperty(new Response(world.press === 200 ? "" : JSON.stringify({ detail: "the database does not answer" }), { status: world.press, headers: { "Content-Type": "application/json" } }), "url", { value: `http://here${path}` });
    }
    if (path in world.pages) return reply(world.pages[path]);
    const start = /^\/api\/capabilities\/(.+)\/runs$/.exec(path);
    if (start && init?.method === "POST") {
      const id = start[1]!, { given } = JSON.parse(init.body as string) as { given: Record<string, unknown> };
      const no = world.refuse[id];
      if (no) return reply({ detail: no[1] }, no[0]);
      return reply({ id: begin(id, given) }, 201);
    }
    const run = world.runs.get(path.replace("/api/runs/", ""));
    if (!run) return reply({ detail: "no such run" }, 404);
    return reply(world.hold.has(run.ref) ? { ...run, ...blank, id: run.id, ref: run.ref } : run);
  }));
});
afterEach(() => vi.unstubAllGlobals());

export const place: Place = { key: "INFY", url: new URLSearchParams(), portfolio: "Main", held: [], market: "IN", names: ["Main"], plans: [], reading: false, lost: "" };
export const known = (...ids: string[]) => { world.services = ids.map((id) => ({ id, title: id, writes: false, fields: [] })); };
export const queries = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });
/** Puts something on a page of its own, with a search and an address that a test can look at. */
export const put = (what: ReactNode, held = queries()) =>
  render(<QueryClientProvider client={held}><MemoryRouter>{what}</MemoryRouter></QueryClientProvider>);

export const table = (title: string, columns: string[], ...rows: Value[][]) => ({ title, columns, units: columns.map(() => ""), told: false, rows });
