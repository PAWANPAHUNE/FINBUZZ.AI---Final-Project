import { afterEach, expect, it, vi } from "vitest";
import { ownJobs } from "./jobs";

afterEach(() => vi.unstubAllGlobals());

it("finds the jobs behind any number of services, each once and the newest first", async () => {
  const line = (id: string, at: string, kind: string, ref: string) => ({ id, created_at: at, kind, ref });
  const held: Record<string, unknown[]> = {
    "/api/runs?kind=gym": [line("b", "2026-12-26T10:00:00+05:30", "gym", "gym.task"), line("a", "2026-12-24T10:00:00+05:30", "gym", "gym.task")],
    "/api/runs?ref=gym.task": [line("c", "2026-12-26T11:00:00+05:30", "service", "gym.task"), line("b", "2026-12-26T10:00:00+05:30", "gym", "gym.task")],
  };
  vi.stubGlobal("fetch", async (path: string) => new Response(JSON.stringify({ runs: held[path] }), { status: held[path] ? 200 : 404, headers: { "Content-Type": "application/json" } }));
  expect((await ownJobs()).map((r) => r.id)).toEqual(["c", "b", "a"]);
});
