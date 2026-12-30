import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, RouterProvider } from "react-router";
import { beforeEach, expect, test, vi } from "vitest";
import type { Approval } from "../api/types";
import { answered, known, queries, table, world } from "../workspaces/world";
import { FirstPage } from "./FirstPage";
import { Guide } from "./Guide";
import { hang } from "./Hang";
import { EXAMPLE, exampleHoldings, stepAt, STEPS } from "./visit";

const NONE = { status: "done", state: "Done", reason: "there is no saved portfolio yet", result: { status: "not_evaluable", reason_code: "no_portfolio", payload: null } } as never;
let saved: string[] = [];

beforeEach(() => {
  localStorage.clear();
  saved = [];
  known("portfolio.list", "report.daily", "portfolio.health", "portfolio.save", "portfolio.delete");
  for (const s of world.services) s.writes = /save|delete/.test(s.id);
  world.pages["/api/shell"] = { stop: "open", email: "a@example.com", waiting: 0 };
  world.work = (capability) => (capability === "portfolio.list" ? (saved.length ? answered("Saved.", { tables: [table("Saved portfolios", ["Name"], ...saved.map((n) => [n]))] }) : NONE)
    : capability === "report.daily" ? answered("The day.", { tables: [table("Your portfolios today", ["Portfolio"], ...saved.map((n) => [n]))] }) : answered("Fine."));
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  vi.stubGlobal("EventSource", class { addEventListener() {} close() {} });
});

function open(at = "/app/first") {
  const router = createMemoryRouter([
    { path: "/app/first", element: <><Guide /><FirstPage /></> },
    { path: "*", element: <><Guide /><h1>A real page</h1></> },
  ], { initialEntries: [at] });
  return { router, ...render(<QueryClientProvider client={queries()}><RouterProvider router={router} /></QueryClientProvider>) };
}
const says = () => document.body.textContent!.replace(/\s+/g, " ");

test("with nothing saved it asks one thing, and the example says in its name that nobody owns it", async () => {
  world.work = (capability) => (capability === "portfolio.save" ? { status: "paused", state: "Waits", reason_code: "approval" } : NONE);
  const { router } = open();
  expect(await screen.findByRole("heading", { name: "Where shall we begin?" })).toBeTruthy();
  const asked: Approval = { id: "a1", run_id: "run-2", action: "portfolio.save", says: "Save Made-up example with 8 holdings, listed below?", given: { name: EXAMPLE }, asked_at: new Date().toISOString(), expires_at: new Date(Date.now() + 9e7).toISOString() };
  world.pages["/api/approvals"] = { waiting: [asked] };
  fireEvent.click(await screen.findByRole("button", { name: "Look round" }));
  await waitFor(() => expect(world.started.at(-1)).toEqual({ capability: "portfolio.save", given: exampleHoldings() }));
  await waitFor(() => expect(router.state.location.search).toBe(`?result=run-${world.started.length}`));
  expect(exampleHoldings().name).toMatch(/made-up/i);
  // Nothing says yes in the place of the person.
  expect(vi.mocked(fetch).mock.calls.filter(([path]) => String(path).startsWith("/api/approvals/"))).toEqual([]);
});

test("begin with my own opens the form, and the steps wait there", async () => {
  const { router } = open();
  fireEvent.click(await screen.findByRole("link", { name: "Begin with my own" }));
  await waitFor(() => expect(router.state.location.pathname).toBe("/app/c/portfolio.save"));
  expect(await screen.findByText(/Type a few shares, or take a statement/)).toBeTruthy();
  expect(world.started.some((s) => s.capability === "portfolio.save")).toBe(false);
});

test("not now is remembered, for this account only", async () => {
  const first = open();
  fireEvent.click(await screen.findByRole("button", { name: /Not now/ }));
  await waitFor(() => expect(first.router.state.location.pathname).toBe("/app"));
  expect(screen.queryByRole("region", { name: "Shown round" })).toBeNull();
  const kept = localStorage.getItem("finbuzz.first")!;
  expect(Object.values(JSON.parse(kept) as object)).toEqual(["over"]);
  expect(kept).not.toContain("example.com");
});

test("the four steps go over the real pages, can be left, and say where they are found again", async () => {
  saved = ["Main"];
  const { router } = open();
  fireEvent.click(await screen.findByRole("button", { name: "Show me round" }));
  for (const [n, step] of STEPS.entries()) {
    await waitFor(() => expect(router.state.location.pathname).toBe(step.to));
    await waitFor(() => expect(says()).toContain(step.says));
    expect(screen.getByRole("link", { current: "step" }).textContent).toContain(step.name);
    if (n < 3) fireEvent.click(screen.getByRole("link", { name: `Next: ${STEPS[n + 1]!.name}` }));
  }
  fireEvent.click(screen.getByRole("button", { name: "Done" }));
  expect(await screen.findByText(/You find this again under/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(screen.queryByText(/You find this again/)).toBeNull();
});

test("who goes by the menu is met there, and on any other page the next step waits", async () => {
  saved = ["Main"];
  const { router } = open();
  fireEvent.click(await screen.findByRole("button", { name: "Show me round" }));
  await act(() => router.navigate("/app/agents"));
  await waitFor(() => expect(says()).toContain(STEPS[2]!.says));
  await act(() => router.navigate("/app/research/share/INFY"));
  expect(await screen.findByRole("link", { name: "Go on: Hand over a job" })).toBeTruthy();
});

test("nothing is claimed of a page that is still empty", async () => {
  open();
  fireEvent.click(await screen.findByRole("link", { name: "Begin with my own" }));
  fireEvent.click(await screen.findByRole("link", { name: "Go on: Read your day" }));
  expect(await screen.findByText(new RegExp(STEPS[0]!.empty!))).toBeTruthy();
});

test("the metal keeps inside its place, and the amber drop stands apart from the silver", () => {
  for (const [width, high] of [[1240, 300], [358, 168]] as const) {
    const { bars, hung } = hang([5, 3, 1, 1, 2, 4, 2, 1], width, high);
    for (const h of hung) { expect(h.x - h.r).toBeGreaterThanOrEqual(-1); expect(h.x + h.r).toBeLessThanOrEqual(width + 1); expect(h.y + h.r).toBeLessThanOrEqual(high + 1); }
    const yours = hung.at(-1)!;
    expect(yours.gold).toBe(true);
    expect(yours.x - yours.r).toBeGreaterThan(bars[0]!.to);
  }
  expect([stepAt("/app/"), stepAt("/app/harness"), stepAt("/app/lab/test")]).toEqual([1, 4, 0]);
});
