import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AskBar } from "./AskBar";

const INFY = { symbol: "INFY", name: "Infosys", kind: "share", market: "IN" };
let sent: string[], slow: number;
beforeEach(() => {
  sent = [];
  slow = 0;
  vi.stubGlobal("fetch", async (path: string, more: RequestInit = {}) => {
    sent.push(`${more.method ?? "GET"} ${path}${more.body ? ` ${String(more.body)}` : ""}`);
    if (path.startsWith("/api/names")) await new Promise((r) => setTimeout(r, slow));
    const said = path.startsWith("/api/names") ? { names: path.includes("find=infosys&market=IN") ? [INFY] : [] } : path === "/api/services" ? { services: [] } : { id: "r9" };
    return new Response(JSON.stringify(said), { status: 200, headers: { "Content-Type": "application/json" } });
  });
});
afterEach(() => vi.unstubAllGlobals());

const Bar = () => { const [open, setOpen] = useState(false); return <AskBar open={open} onOpen={setOpen} />; };
const show = () => {
  const router = createMemoryRouter([{ path: "*", Component: Bar }], { initialEntries: ["/app"] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><RouterProvider router={router} /></QueryClientProvider>);
  return { where: () => router.state.location.pathname + router.state.location.search, box: screen.getByRole("combobox") as HTMLInputElement };
};
const type = (box: HTMLElement, value: string) => { fireEvent.focus(box); fireEvent.change(box, { target: { value } }); };
const asked = () => sent.filter((s) => s.startsWith("POST"));

it("opens a share by its name", async () => {
  const { box, where } = show();
  type(box, "infosys");
  await waitFor(() => expect(screen.getAllByRole("option")[0]!.textContent).toContain("InfosysShare, INFY"));
  fireEvent.keyDown(box, { key: "Enter" });
  await waitFor(() => expect(where()).toBe("/app/research/share/INFY"));
  expect(asked()).toEqual([]);
});

it("a name typed fast is looked up first and never becomes a question to a model", async () => {
  slow = 60;
  const { box, where } = show();
  type(box, "infosys");
  fireEvent.keyDown(box, { key: "Enter" });
  await waitFor(() => expect(where()).toBe("/app/research/share/INFY"));
  expect(asked()).toEqual([]);
});

it("walks the lines by key, and Escape leaves without doing anything", () => {
  const { box, where } = show();
  type(box, "What is a bond?");
  const at = () => screen.getAllByRole("option").findIndex((o) => o.getAttribute("aria-selected") === "true");
  expect(at()).toBe(0);
  fireEvent.keyDown(box, { key: "ArrowUp" });
  expect(at()).toBe(1);
  expect(box.getAttribute("aria-activedescendant")).toBe(screen.getAllByRole("option")[1]!.id);
  expect(screen.getByRole("button").textContent).toContain("The agents take this");
  fireEvent.keyDown(box, { key: "Escape" });
  expect(box.getAttribute("aria-expanded")).toBe("false");
  expect(where()).toBe("/app");
  expect(asked()).toEqual([]);
});

it("the way that was chosen is the way it goes", async () => {
  const { box, where } = show();
  type(box, "What is a bond?");
  fireEvent.keyDown(box, { key: "Enter" });
  await waitFor(() => expect(where()).toBe("/app/ask?result=r9"));
  expect(asked()).toEqual(['POST /api/runs {"question":"What is a bond?"}']);
  type(box, "What is a bond?");
  fireEvent.click(screen.getAllByRole("option")[1]!);
  await waitFor(() => expect(where()).toBe("/app/agents/r9"));
});
