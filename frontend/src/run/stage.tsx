import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render } from "@testing-library/react";
import type { ReactNode } from "react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { vi } from "vitest";
import type { Approval, Run, Step } from "../api/types";
import { recorded, type Recorded } from "./recorded";

/** Plays a recorded run to a page, event by event, as the server would send it. Only for tests. */
export class Stage {
  static CLOSED = 2;
  readonly tape: Recorded;
  readonly sent: { method: string; path: string; body: unknown }[] = [];
  /** What the routes answer that are not part of the run. */
  readonly other: Record<string, unknown> = {
    "/api/services": { services: [{ name: "Sums", capabilities: [{ id: "sums.loan", title: "Loan payment" }] }] },
    "/api/gym/agents": { agents: [{ id: "master-orchestrator", name: "Lead agent", does: "Leads", engine: "claude", private: false, asks: [], skills: [] }] },
    "/api/files": { files: [] }, "/api/runs": { runs: [] },
  };
  waiting: Approval[] = [];
  now: Run;
  at = 0;
  /** The connections the page made. */
  ears: { heard: Record<string, (e: { data: string }) => void>; onerror: (() => void) | null; readyState: number }[] = [];
  refuse: Record<string, { status: number; detail: string }> = {};

  constructor(name: string) {
    this.tape = recorded(name);
    // The questions were recorded with their last day, which has passed since.
    const open = new Date(Date.now() + 86_400_000).toISOString();
    for (const asked of this.tape.waiting) asked.expires_at = open;
    this.now = { ...this.tape.last, ...(this.tape.events[0]!.data as Run), steps: [] };
    const { ears } = this;
    vi.stubGlobal("EventSource", class {
      static CLOSED = 2;
      readyState = 1;
      onerror: (() => void) | null = null;
      heard: Record<string, (e: { data: string }) => void> = {};
      constructor() { ears.push(this); }
      addEventListener(event: string, then: (e: { data: string }) => void) { this.heard[event] = then; }
      close() { this.readyState = 2; }
    });
    vi.stubGlobal("fetch", vi.fn(async (path: string, more: RequestInit = {}) => {
      const method = more.method ?? "GET";
      if (method !== "GET") this.sent.push({ method, path, body: typeof more.body === "string" ? JSON.parse(more.body) : more.body });
      const no = this.refuse[path];
      if (no) return Response.json({ detail: no.detail }, { status: no.status });
      if (method !== "GET") return Response.json(this.other[`${method} ${path}`] ?? { ok: true });
      const step = /steps\/(\d+)$/.exec(path);
      if (step) return Response.json(this.tape.steps[step[1]!]);
      if (path === "/api/approvals") return Response.json({ waiting: this.waiting });
      if (path === `/api/runs/${this.now.id}`) return Response.json(this.now);
      return path in this.other ? Response.json(this.other[path]) : Response.json({ detail: "not found" }, { status: 404 });
    }));
  }

  /** The run is over already. */
  finished(): this {
    this.now = this.tape.last;
    return this;
  }

  say(name: string, data: unknown): void {
    act(() => this.ears.at(-1)!.heard[name]!({ data: JSON.stringify(data) }));
  }

  /** Plays until the event that `until` finds, with it, or to the end. */
  async play(until?: (event: Recorded["events"][number]) => boolean): Promise<void> {
    while (this.at < this.tape.events.length) {
      const event = this.tape.events[this.at++]!;
      this.keep(event);
      if (event.name === "state") this.say("state", this.now);
      else this.say(event.name, event.data);
      await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
      if (until?.(event)) return;
    }
  }

  /** What the server holds after an event, also when no page hears it. */
  keep({ name, data }: Recorded["events"][number]): void {
    if (name === "step") this.now = { ...this.now, steps: [...this.now.steps, this.tape.steps[(data as Step).id]!] };
    if (name === "status") this.now = { ...this.now, ...(data as Partial<Run>) };
    if (name === "text") { const { whole, more = "" } = data as { whole?: string; more?: string }; this.now = { ...this.now, partial: whole ?? this.now.partial + more }; }
    if (name === "done") this.now = this.tape.last;
    this.waiting = this.now.reason_code === "approval" ? this.tape.waiting.map((a) => ({ ...a, expires_at: new Date(Date.now() + 47 * 3_600_000).toISOString() })) : [];
  }

  /** Puts a page on the screen. `keeps`: for so many ms what was read counts as new, as in main.tsx. */
  show(page: ReactNode, address = "/", path = "*", keeps = 0) {
    const router = createMemoryRouter([{ path, element: page }, { path: "*", element: <p>Another page</p> }].slice(0, path === "*" ? 1 : 2), { initialEntries: [address] });
    const queries = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: keeps } } });
    return { router, ...render(<QueryClientProvider client={queries}><RouterProvider router={router} /></QueryClientProvider>) };
  }
}
