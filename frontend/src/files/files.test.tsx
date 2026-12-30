import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import { FilesPage } from "./FilesPage";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("asks what goes with a file, ticks nothing by itself and sends what was ticked", async () => {
  const file = { id: "f1", name: "made-up.csv", kind: "csv", size: 2048, privacy: "local", run_id: null, locked: false, created_at: "2026-01-05T10:00:00Z" };
  const sent: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (path: string, more: RequestInit = {}) => {
    if (more.method === "DELETE") sent.push(path);
    const body = path.endsWith("/left") ? { runs: 3, holdings: 1, changed: 2, portfolios: ["Main"] } : { files: [file], deleted: "f1" };
    return new Response(JSON.stringify(body));
  }));
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={queries}><MemoryRouter><FilesPage /></MemoryRouter></QueryClientProvider>);
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Delete made-up.csv" }));
  const runs = await screen.findByRole("checkbox", { name: /Delete the 3 runs/ });
  const holdings = screen.getByRole("checkbox", { name: /Delete the 1 holding that/ });
  expect([runs, holdings].map((box) => (box as HTMLInputElement).checked)).toEqual([false, false]);
  expect(screen.getByText(/2 holdings with sales/)).toBeTruthy();
  expect(screen.getByText(/The saved holdings of Main/)).toBeTruthy();
  await user.click(runs);
  await user.click(screen.getByRole("button", { name: "Yes, delete made-up.csv" }));
  await vi.waitFor(() => expect(sent).toEqual(["/api/files/f1?runs=true"]));
});
