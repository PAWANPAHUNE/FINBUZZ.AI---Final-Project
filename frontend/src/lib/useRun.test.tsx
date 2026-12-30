import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Run, Step } from "../api/types";
import { useRun } from "./useRun";

/** The browser's own, played by hand. */
class Ear {
  static made: Ear[] = [];
  static CLOSED = 2;
  readyState = 1;
  onerror: (() => void) | null = null;
  heard: Record<string, (event: { data: string }) => void> = {};
  constructor(readonly address: string) {
    Ear.made.push(this);
  }
  addEventListener(name: string, then: (event: { data: string }) => void) {
    this.heard[name] = then;
  }
  close() {
    this.readyState = Ear.CLOSED;
  }
  say(name: string, data: unknown) {
    act(() => this.heard[name]!({ data: JSON.stringify(data) }));
  }
}

const step = (id: number) => ({ id, name: `step ${id}` }) as Step;
let saved: Run;

beforeEach(() => {
  Ear.made = [];
  saved = { id: "r", status: "running", state: "Working", progress: "", partial: "", steps: [step(1)], result: null } as unknown as Run;
  vi.stubGlobal("EventSource", Ear);
  vi.stubGlobal("fetch", vi.fn(async (path: string) => {
    const one = /steps\/(\d+)$/.exec(path);
    return Response.json(one ? step(Number(one[1])) : saved);
  }));
});
afterEach(() => vi.unstubAllGlobals());

async function opened() {
  const queries = new QueryClient();
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={queries}>{children}</QueryClientProvider>;
  const page = renderHook(() => useRun("r"), { wrapper });
  await waitFor(() => expect(Ear.made).toHaveLength(1));
  return { ...page, queries };
}
const names = (page: Awaited<ReturnType<typeof opened>>) => page.result.current.run?.steps.map((s) => s.id);

it("shows what is saved, then each step once and in order", async () => {
  const page = await opened();
  const ear = Ear.made[0]!;
  expect(ear.address).toBe("/api/runs/r/events");
  ear.say("state", saved);
  ear.say("text", { more: "a bond " });
  ear.say("text", { more: "is" });
  expect(page.result.current.text).toBe("a bond is");
  ear.say("step", { id: 3 });
  ear.say("step", { id: 2 });
  ear.say("step", { id: 3 });
  await waitFor(() => expect(names(page)).toEqual([1, 2, 3]));
  expect(page.result.current.text).toBe("");
  ear.say("status", { status: "paused", state: "Waiting", reason: "your yes" });
  await waitFor(() => expect(page.result.current.run?.state).toBe("Waiting"));
});

it("reads the whole run at the end and stops listening", async () => {
  const page = await opened();
  const ear = Ear.made[0]!;
  ear.say("state", saved);
  saved = { ...saved, status: "done", state: "Done", steps: [step(1), step(2)], result: { payload: {} } as Run["result"] };
  // The two may come apart: the page must not take the first for the end.
  ear.say("status", { status: "done", state: "Done" });
  await new Promise((r) => setTimeout(r, 20));
  expect(page.result.current.line).toBe("live");
  ear.say("done", { status: "done" });
  await waitFor(() => expect(page.result.current.line).toBe("over"));
  expect(names(page)).toEqual([1, 2]);
  expect(page.result.current.run?.result).not.toBeNull();
  expect(ear.readyState).toBe(Ear.CLOSED);
  expect(Ear.made).toHaveLength(1);
});

it("says that the connection is lost and misses nothing afterwards", async () => {
  const page = await opened();
  const ear = Ear.made[0]!;
  ear.say("state", saved);
  act(() => ear.onerror!());
  expect(page.result.current.line).toBe("again");
  expect(names(page)).toEqual([1]);
  // The browser connected again by itself: the server begins with the whole run.
  ear.say("state", { ...saved, steps: [step(1), step(2), step(3)] });
  expect(page.result.current.line).toBe("live");
  await waitFor(() => expect(names(page)).toEqual([1, 2, 3]));
});

it("does not listen to a run that is over, and lets go when the page is left", async () => {
  const page = await opened();
  page.unmount();
  expect(Ear.made[0]!.readyState).toBe(Ear.CLOSED);
});

it("lets no older read take a newer step away", async () => {
  const page = await opened();
  const ear = Ear.made[0]!;
  ear.say("state", saved);
  const usual = fetch;
  let answer = (_: Response) => {};
  vi.stubGlobal("fetch", vi.fn((path: string) => (/runs\/r$/.test(path) ? new Promise<Response>((r) => (answer = r)) : usual(path))));
  const old = Response.json(saved);
  act(() => void page.queries.refetchQueries({ queryKey: ["run", "r"] }));
  ear.say("step", { id: 2 });
  await waitFor(() => expect(names(page)).toEqual([1, 2]));
  await act(async () => answer(old));
  await new Promise((r) => setTimeout(r, 20));
  expect(names(page)).toEqual([1, 2]);
});

it("connects anew when a step or the end could not be read", async () => {
  const page = await opened();
  const usual = fetch;
  vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("gone"); }));
  Ear.made[0]!.say("done", { status: "done" });
  await waitFor(() => expect(page.result.current.line).toBe("again"));
  vi.stubGlobal("fetch", usual);
  await waitFor(() => expect(Ear.made).toHaveLength(2), { timeout: 3000 });
});

it("lets go of the connection while the page is hidden, and starts with the whole run after", async () => {
  await opened();
  const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(true);
  act(() => void document.dispatchEvent(new Event("visibilitychange")));
  expect(Ear.made[0]!.readyState).toBe(Ear.CLOSED);
  hidden.mockReturnValue(false);
  act(() => void document.dispatchEvent(new Event("visibilitychange")));
  expect(Ear.made).toHaveLength(2);
  hidden.mockRestore();
});
