import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";
import { expect, test, vi } from "vitest";
import type { RunLine } from "../api/types";
import { answered, known, made, put, table, world } from "../workspaces/world";
import { MemoryPage } from "./MemoryPage";
import { leftOf, modelName } from "./models";
import { mostTied, placed } from "./net";
import { ServicesPage } from "./ServicesPage";
import { StopPage } from "./StopPage";

// ---------- The stop switch ----------

const shell = (stop: string) => { world.pages["/api/shell"] = { stop, email: "a@example.com", waiting: 0 }; };

test("one press stops all orders, with the reason, and says so", async () => {
  known("risk.switch");
  shell("open");
  put(<StopPage />);
  expect(await screen.findByText("Orders are allowed.")).toBeTruthy();
  await userEvent.type(screen.getByLabelText(/Why/), "a strange price");
  shell("stopped");
  await userEvent.click(screen.getByRole("button", { name: "Yes, stop all orders" }));
  expect(await screen.findByText("All orders are stopped.")).toBeTruthy();
  expect(world.pressed).toEqual([["/stop", "reason=a+strange+price"]]);
});

test("a saved reading of the switch from before a press never speaks against it", async () => {
  known("risk.switch");
  shell("stopped");
  const then = new Date(Date.now() - 60_000).toISOString();
  world.runs.set("old", made("old", "risk.switch", {}, then, answered("Orders are allowed.", { data: { allowed: true } })));
  world.recent = [{ id: "old", ref: "risk.switch", has_answer: true, created_at: then, title: "" } as RunLine];
  world.work = () => answered("Orders are stopped: a strange price.", { data: { allowed: false } });
  put(<StopPage />);
  expect(await screen.findByText(/A strange price\./)).toBeTruthy();
  expect(screen.queryByText(/allowed/i, { selector: "p" })).toBeNull();
});

test("when orders are allowed again in another window, this one does not go on saying that they are stopped", async () => {
  known("risk.switch");
  shell("open");
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  put(<StopPage />, queries);
  world.pages["/api/shell"] = { stop: "stopped" };
  await userEvent.click(await screen.findByRole("button", { name: "Yes, stop all orders" }));
  expect(await screen.findByText("All orders are stopped.")).toBeTruthy();
  shell("open");
  await queries.invalidateQueries({ queryKey: ["shell"] });
  expect(await screen.findByText("Orders are allowed.")).toBeTruthy();
  expect(screen.queryByText("All orders are stopped.")).toBeNull();
});

test("orders are allowed again on the same page, with the question once and one yes", async () => {
  vi.stubGlobal("EventSource", class { addEventListener() {} close() {} });
  known("risk.switch", "risk.allow_orders");
  shell("stopped");
  world.hold.add("risk.allow_orders");
  world.pages["/api/approvals"] = { waiting: [{ id: "a1", run_id: "run-2", action: "risk.allow_orders", says: "Allow orders again?", given: { reason: "All is well" }, asked_at: new Date().toISOString(), expires_at: new Date(Date.now() + 86_400_000).toISOString() }] };
  world.work = (id) => (id === "risk.switch" ? answered("Orders are stopped: a test.", { data: { allowed: false } }) : {});
  put(<StopPage />);
  expect(await screen.findByRole("heading", { name: "May orders go out again?" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Yes, stop all orders" })).toBeNull();
  await userEvent.type(screen.getByLabelText(/Why/), "All is well");
  await userEvent.click(screen.getByRole("button", { name: "Allow orders again" }));
  expect(await screen.findByText("Allow orders again?")).toBeTruthy();
  expect(world.started.filter((s) => s.capability === "risk.allow_orders")).toEqual([{ capability: "risk.allow_orders", given: { reason: "All is well" } }]);
  expect(screen.getAllByRole("button", { name: /^Yes/ })).toHaveLength(1);
});

test("a press that failed says that orders are not stopped", async () => {
  known("risk.switch");
  shell("open");
  world.press = 503;
  put(<StopPage />);
  await userEvent.click(await screen.findByRole("button", { name: "Yes, stop all orders" }));
  expect((await screen.findByRole("alert")).textContent).toContain("Orders are NOT stopped by this press.");
  expect(screen.queryByText("All orders are stopped.")).toBeNull();
});

test("the switch can be pressed also when its state cannot be read", async () => {
  known("risk.switch");
  put(<StopPage />);
  expect(await screen.findByText("Whether orders are stopped is not known.")).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Yes, stop all orders" }));
  await waitFor(() => expect(world.pressed).toHaveLength(1));
});

// ---------- Memory ----------

test("a word finds a note, and what was asked stays out of the address", async () => {
  known("memory.search");
  world.work = () => answered("1 note answers this.", { tables: [table("Best first", ["Text", "Kind", "Score"], ["I never add to a losing trade", "lesson", 0.9])] });
  put(<MemoryPage />);
  await userEvent.type(screen.getByLabelText("Find a note"), "losing");
  await userEvent.click(screen.getByRole("button", { name: "Find it" }));
  expect(await screen.findByText("I never add to a losing trade")).toBeTruthy();
  expect(world.started).toContainEqual({ capability: "memory.search", given: { question: "losing" } });
  expect(screen.queryByText("Score")).toBeNull();
  expect(location.href).not.toContain("losing");
});

test("names keep their distance, stay in the picture and stand in the same places every time", () => {
  const names = Array.from({ length: 12 }, (_, n) => ({ id: `${n}`, name: `Name ${n}`, kind: "company" }));
  const ties = names.slice(1).map((n, k) => ({ from: n.id, to: k % 2 ? "0" : "1", how: "supplies" })).filter((t) => t.from !== t.to);
  const at = placed(names, ties, 1240, 420);
  expect(placed(names, ties, 1240, 420)).toEqual(at);
  for (const a of at) {
    expect(a.x >= 0 && a.x <= 1240 && a.y >= 0 && a.y <= 420).toBe(true);
    for (const b of at) if (a !== b) expect(Math.hypot(a.x - b.x, a.y - b.y)).toBeGreaterThan(48);
  }
  const few = mostTied(names, ties, 3);
  expect(few.names.map((n) => n.id).slice(0, 2).sort()).toEqual(["0", "1"]);
  expect(few.ties.every((t) => few.names.some((n) => n.id === t.from) && few.names.some((n) => n.id === t.to))).toBe(true);
});

// ---------- Models ----------

test("what is left of a model is said by its nearest end, and nothing is made up when nobody knows", () => {
  const model = { model: "x", provider: "groq", basis: "free", requests_left: null, requests_limit: null, plan_used: null, stopped: null, off: null, rests_until: null };
  expect(leftOf(model)).toEqual({ part: null, says: "free, not used yet" });
  expect(leftOf({ ...model, requests_left: 25, requests_limit: 100 }).part).toBe(0.25);
  expect(leftOf({ ...model, plan_used: { five_hour: 0.9, seven_day: 0.5 } }).says).toBe("10% left of your five Claude hours");
  expect(leftOf({ ...model, plan_used: { five_hour: 0, seven_day: 0.83 } }).says).toBe("17% left of your Claude week");
  // What cannot be asked at all is not called free, however much was left of it.
  expect(leftOf({ ...model, requests_left: 79, requests_limit: 100, off: "no key is saved" })).toEqual({ part: 0, says: "no key is saved" });
  expect(["openai/gpt-oss-120b", "qwen/qwen3.8-27b", "sonnet", "claude-sonnet-5-6"].map(modelName)).toEqual(["GPT-OSS 120B", "Qwen 3.8 27B", "Claude Sonnet", "Claude Sonnet 5.6"]);
});

// ---------- Services ----------

test("every service is a bead, amber when it changes records, and a word lights only what it finds", async () => {
  const service = (id: string, title: string, writes = false) => ({ id, service: "", title, does: title, items: [], writes, private: false, explains: false, example: {}, fields: [], schema: {} });
  world.services = [service("a.tax", "Tax on gains"), service("a.save", "Save a lot", true), service("b.size", "Position size")];
  // A line of the list asks its router whether it is on its way: only a whole router knows.
  const { container } = render(<QueryClientProvider client={new QueryClient()}><RouterProvider router={createMemoryRouter([{ path: "*", Component: ServicesPage }])} /></QueryClientProvider>);
  expect(await screen.findByText("3 services. What changes your records needs your yes.")).toBeTruthy();
  const beads = (which = "") => container.querySelectorAll(`li circle${which}`).length;
  expect([beads(), beads("[data-yours]")]).toEqual([3, 1]);
  await userEvent.type(screen.getByRole("searchbox", { name: "Find a service" }), "gains");
  await waitFor(() => expect([beads('[data-lit="true"]'), beads('[data-lit="false"]')]).toEqual([1, 2]));
  expect(screen.getByRole("button", { name: /^All 1/ })).toBeTruthy();
});
