import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";
import type { RunLine } from "../api/types";
import { Panels } from "./Panels";
import type { Panel } from "./types";
import { answered, known, made, place, put, queries, world } from "./world";

const panel = (capability: string, more: Partial<Panel> = {}): Panel => ({ capability, title: `Title of ${capability}`, given: () => ({}), show: "headline", ...more });
const show = (panels: Panel[]) => put(<Panels panels={panels} place={place} />);
const section = (name: string) => screen.getByRole("group", { name });

test("a panel starts its service with its inputs, shows the part it asks for and leads to the whole", async () => {
  known("data.prices");
  world.work = () => answered("INFY closed.", { facts: [{ label: "Last", value: 10.5, unit: "INR", how: "" }, { label: "Not here", value: 1, unit: "", how: "" }] });
  show([panel("data.prices", { given: ({ key }) => ({ symbol: key }), show: ["headline", "facts"], only: ["Last"] })]);
  expect(await screen.findByText("INFY closed.")).toBeTruthy();
  expect(world.started).toEqual([{ capability: "data.prices", given: { symbol: "INFY" } }]);
  expect(screen.getByText("₹10.50")).toBeTruthy();
  expect(screen.queryByText("Not here")).toBeNull();
  // The address carries the id of the run and nothing of what is in it.
  expect(screen.getByRole("link", { name: /Open in full/ }).getAttribute("href")).toBe("/app/c/data.prices?result=run-1");
});

test("a service that this build does not have leaves nothing behind, no promise either, and the others work", async () => {
  known("data.prices");
  show([panel("research.company"), panel("data.prices")]);
  expect(await screen.findByText("Fine.")).toBeTruthy();
  expect(document.body.textContent).not.toMatch(/yet|research\.company/i);
  expect(world.started.map((s) => s.capability)).toEqual(["data.prices"]);
});

test("a panel never starts a service that writes", async () => {
  world.services = [{ id: "journal.write", title: "", writes: true, fields: [] }];
  show([panel("journal.write")]);
  await waitFor(() => expect(section("Title of journal.write").textContent).toContain("changes your records"));
  expect(world.started).toEqual([]);
});

test("a service that is switched off gives the server's reason", async () => {
  known("backtest.run");
  world.refuse["backtest.run"] = [403, "Backtest is built but switched off until it is legally cleared"];
  show([panel("backtest.run")]);
  await waitFor(() => expect(section("Title of backtest.run").textContent).toContain("switched off until it is legally cleared"));
});

test("no answer gives the reason and the first step, and nothing in its place", async () => {
  known("news.calendar");
  world.work = () => ({ status: "done", state: "No answer", reason: "nobody could say what happens. Save the file", result: null });
  show([panel("news.calendar", { first: { says: "", link: { text: "Read the files", to: "/app/c/data.import" } } })]);
  await waitFor(() => expect(section("Title of news.calendar").textContent).toContain("Nobody could say what happens."));
  expect(screen.getByRole("link", { name: "Read the files" })).toBeTruthy();
});

test("a slow service shows its last answer with its age first, then the new one", async () => {
  known("market.breadth");
  const old = new Date(Date.now() - 2 * 86_400_000).toISOString();
  world.runs.set("old", made("old", "market.breadth", {}, old, answered("The old one.")));
  world.old = ({ id }) => (id === "old" ? "This is of Wed 23 Dec 2026, and a newer trading day is over." : "");
  world.work = () => answered("The new one.");
  world.hold.add("nothing");
  let let_go = () => {};
  const real = globalThis.fetch;
  vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
    if (path === "/api/runs/run-1") await new Promise<void>((done) => { let_go = done; });
    return real(path, init);
  }));
  show([panel("market.breadth")]);
  expect(await screen.findByText("The old one.")).toBeTruthy();
  expect(section("Title of market.breadth").textContent).toContain("is being worked out again");
  await waitFor(() => { let_go(); expect(screen.getByText("The new one.")).toBeTruthy(); });
  expect(screen.queryByText("The old one.")).toBeNull();
});

test("an answer that is new enough is not worked out again", async () => {
  known("market.breadth");
  const now = new Date(Date.now() - 60_000).toISOString();
  world.runs.set("new", made("new", "market.breadth", {}, now, answered("Of a minute ago.")));
  world.recent = [{ id: "new", ref: "market.breadth", has_answer: true, created_at: now, title: "" } as RunLine];
  show([panel("market.breadth")]);
  expect(await screen.findByText("Of a minute ago.")).toBeTruthy();
  await new Promise((done) => setTimeout(done, 60));
  expect(world.started).toEqual([]);
});

test("a page asks for all its saved answers in one request, and says that it wants them renewed", async () => {
  known("a.a", "a.b", "a.c", "a.d");
  show([panel("a.a"), panel("a.b", { given: () => ({ symbol: "INFY" }) }), panel("a.c", { when: "last" }), panel("a.d", { when: "press" })]);
  await waitFor(() => expect(world.asked).toHaveLength(1));
  expect(world.asked[0]).toEqual([
    { capability: "a.a", given: {}, renew: true }, { capability: "a.b", given: { symbol: "INFY" }, renew: true },
    // Only a press starts these two, so nothing is renewed.
    { capability: "a.c", given: {}, any_values: true }, { capability: "a.d", given: {} },
  ]);
});

test("a record that changes while the page is open renews what rests on it", async () => {
  known("portfolio.health");
  world.services.push({ id: "portfolio.save", title: "", writes: true, fields: [] });
  world.runs.set("before", made("before", "portfolio.health", {}, new Date(Date.now() - 60_000).toISOString(), answered("Before.")));
  world.work = () => answered("After.");
  const held = queries();
  put(<Panels panels={[panel("portfolio.health")]} place={place} />, held);
  expect(await screen.findByText("Before.")).toBeTruthy();
  expect(world.started).toEqual([]);
  // Asked for ten hours ago, and the yes came only now: the end of the change counts.
  world.old = ({ id }) => (id === "before" ? "A record of yours that belongs to this changed after it." : "");
  world.recent = [{ id: "w", ref: "portfolio.save", has_answer: true, created_at: new Date(Date.now() - 36_000_000).toISOString(), seconds: 36_000, title: "" } as RunLine];
  await held.invalidateQueries({ queryKey: ["runs"] });
  expect(await screen.findByText("After.")).toBeTruthy();
});

test("a renewal that brings nothing leaves the old answer, with why it no longer holds", async () => {
  known("market.breadth");
  world.runs.set("old", made("old", "market.breadth", {}, new Date(Date.now() - 86_400_000).toISOString(), answered("The old one.")));
  world.old = () => "This is of Wed 23 Dec 2026, and a newer trading day is over.";
  world.work = () => ({ status: "done", state: "No answer", reason: "the source does not answer", result: null });
  show([panel("market.breadth")]);
  expect(await screen.findByText(/a newer trading day is over/)).toBeTruthy();
  expect(screen.getByText("The old one.")).toBeTruthy();
  await new Promise((done) => setTimeout(done, 80));
  // Not again and again: the page looks once more in ten minutes.
  expect(world.started).toHaveLength(1);
});

test("what was taken away does not stay on the page from an older answer", async () => {
  known("portfolio.list");
  world.runs.set("old", made("old", "portfolio.list", {}, new Date(Date.now() - 60_000).toISOString(), answered("One is saved.")));
  world.old = ({ id }) => (id === "old" ? "A record of yours that belongs to this changed after it." : "");
  world.work = () => ({ status: "done", state: "Done", reason: "there is no saved portfolio yet", result: { status: "not_evaluable", reason_code: "no_portfolio", payload: null } }) as never;
  show([panel("portfolio.list")]);
  expect(await screen.findByText(/there is no saved portfolio yet/i)).toBeTruthy();
  expect(screen.queryByText("One is saved.")).toBeNull();
});

test("the answer to other inputs is never shown as this one", async () => {
  world.services = [{ id: "data.prices", title: "", writes: false, fields: [{ name: "symbol", usual: null }, { name: "market", usual: "IN" }] }];
  const now = new Date().toISOString();
  world.runs.set("tcs", made("tcs", "data.prices", { symbol: "TCS", market: "IN" }, now, answered("TCS closed.")));
  world.runs.set("us", made("us", "data.prices", { symbol: "INFY", market: "US" }, now, answered("INFY in New York.")));
  world.recent = ["tcs", "us"].map((id) => ({ id, ref: "data.prices", has_answer: true, created_at: now, title: "" }) as RunLine);
  world.work = () => answered("INFY closed.");
  show([panel("data.prices", { given: () => ({ symbol: "INFY" }) })]);
  expect(await screen.findByText("INFY closed.")).toBeTruthy();
});

test("two panels of one service run it once, and at most three run at a time", async () => {
  const ids = ["a.a", "a.b", "a.c", "a.d", "a.e"];
  known(...ids);
  ids.forEach((id) => world.hold.add(id));
  show([...ids.map((id) => panel(id)), panel("a.a", { title: "Again" })]);
  await waitFor(() => expect(world.started).toHaveLength(3));
  await new Promise((done) => setTimeout(done, 80));
  expect(world.started).toHaveLength(3);
  world.hold.clear();
  await waitFor(() => expect(screen.getAllByText("Fine.")).toHaveLength(6), { timeout: 4000 });
  expect(world.started.map((s) => s.capability).sort()).toEqual(ids);
});

test("what asks a model waits for a press", async () => {
  known("portfolio.rebalance");
  show([panel("portfolio.rebalance", { when: "press" })]);
  const press = await screen.findByRole("button", { name: /Work it out/ });
  expect(world.started).toEqual([]);
  await userEvent.click(press);
  expect(await screen.findByText("Fine.")).toBeTruthy();
});

test("the last answer of a form is shown, but never one of its example", async () => {
  known("tax.india");
  const at = new Date(Date.now() - 9 * 86_400_000).toISOString();
  world.runs.set("ex", made("ex", "tax.india", { year: "2025-26" }, at, { ...answered("An example."), title: "Example: Indian tax" }));
  world.runs.set("mine", made("mine", "tax.india", { year: "2026-27" }, at, answered("Your tax.")));
  world.recent = [{ id: "ex", ref: "tax.india", has_answer: true, created_at: at, title: "Example: Indian tax" } as RunLine, { id: "mine", ref: "tax.india", has_answer: true, created_at: at, title: "" } as RunLine];
  show([panel("tax.india", { when: "last" })]);
  expect(await screen.findByText("Your tax.")).toBeTruthy();
  expect(world.started).toEqual([]);
});

test("a private answer whose figures were removed after a day is worked out again, not shown empty", async () => {
  known("news.monitor");
  const at = new Date().toISOString();
  world.runs.set("gone", made("gone", "news.monitor", {}, at, { status: "done", state: "No longer kept" }));
  world.recent = [{ id: "gone", ref: "news.monitor", has_answer: false, created_at: at, title: "" } as RunLine];
  show([panel("news.monitor")]);
  expect(await screen.findByText("Fine.")).toBeTruthy();
});

test("a partial answer says so and what is missing, also when only one sentence of it stands here", async () => {
  known("market.regime_daily");
  world.work = () => answered("At most 32% in shares.", { tables: [{ title: "Not there, or old", columns: ["What", "Why"], units: [], told: false, rows: [["Fund flows", "no free source"]] }] }, { status: "partial", reason_code: "part_missing" });
  show([panel("market.regime_daily")]);
  const held = section("Title of market.regime_daily");
  await waitFor(() => expect(held.textContent).toContain("Partial"));
  expect(held.textContent).toContain("Fund flows");
  expect(within(held).getByText("32%").className).toBe("partial");
});

test("a table shows its first rows, says how many there are, and a share leads to its workspace", async () => {
  known("portfolio.show");
  world.work = () => answered("", { tables: [{ title: "Holdings", columns: ["Symbol", "Name", "Quantity"], units: ["", "", ""], told: false, rows: [["INFY", "Infosys", "40"], ["M&M", "Mahindra", "2"], ["ITC", "ITC", "5"]] }] });
  show([panel("portfolio.show", { show: "table:Holdings", only: ["Symbol", "Quantity"], most: 2 })]);
  const table = await screen.findByRole("table");
  expect(within(table).getAllByRole("row")).toHaveLength(3);
  expect(within(table).queryByText("Mahindra")).toBeNull();
  expect(within(table).getByRole("link", { name: "M&M" }).getAttribute("href")).toBe("/app/research/share/M%26M");
  expect(section("Title of portfolio.show").textContent).toContain("2 of 3");
});

test("made-up data is called made up", async () => {
  known("data.prices");
  world.work = () => answered("INFY closed.", {}, { provenance_kind: "synthetic" });
  show([panel("data.prices")]);
  await waitFor(() => expect(section("Title of data.prices").textContent).toContain("Made-up data"));
});

test("a run that still works is no missing answer, also when the page was opened again", async () => {
  known("market.breadth");
  const at = new Date().toISOString();
  world.runs.set("open", made("open", "market.breadth", {}, at, answered("Ready.")));
  world.recent = [{ id: "open", ref: "market.breadth", has_answer: null, created_at: at, title: "" } as RunLine];
  world.hold.add("market.breadth");
  show([panel("market.breadth")]);
  await new Promise((done) => setTimeout(done, 100));
  expect(section("Title of market.breadth").textContent).toContain("Working it out");
  expect(section("Title of market.breadth").textContent).not.toContain("No answer");
  world.hold.clear();
  expect(await screen.findByText("Ready.")).toBeTruthy();
  expect(world.started).toEqual([]);
});

test("whoever leaves gives the places back, and what waited in the line never starts", async () => {
  const ids = ["a.a", "a.b", "a.c", "a.d"];
  known(...ids, "b.b");
  ids.forEach((id) => world.hold.add(id));
  const { unmount } = show(ids.map((id) => panel(id)));
  await waitFor(() => expect(world.started).toHaveLength(3));
  unmount();
  show([panel("b.b")]);
  expect(await screen.findByText("Fine.")).toBeTruthy();
  expect(world.started.map((s) => s.capability)).toEqual(["a.a", "a.b", "a.c", "b.b"]);
});

test("a form that was worked out again takes the place of its older answer, and a changed record is told", async () => {
  known("tax.india");
  world.services.push({ id: "journal.exit", title: "", writes: true, fields: [] });
  const at = (s: number) => new Date(Date.now() - s * 1000).toISOString();
  const line = (id: string, ref: string, s: number) => ({ id, ref, has_answer: true, created_at: at(s), title: "" }) as RunLine;
  world.runs.set("one", made("one", "tax.india", {}, at(900), answered("The first.")));
  world.recent = [line("one", "tax.india", 900)];
  const held = queries();
  put(<Panels panels={[panel("tax.india", { when: "last" })]} place={place} />, held);
  expect(await screen.findByText("The first.")).toBeTruthy();
  world.runs.set("two", made("two", "tax.india", {}, at(0), answered("The second.")));
  world.old = () => "A record of yours that belongs to this changed after it.";
  world.recent = [line("sale", "journal.exit", 0), line("two", "tax.india", 0), line("one", "tax.india", 900)];
  await held.invalidateQueries({ queryKey: ["runs"] });
  expect(await screen.findByText("The second.")).toBeTruthy();
  expect(screen.getByText(/A record of yours that belongs to this changed/)).toBeTruthy();
  expect(world.started).toEqual([]);
});

test("without holdings the page asks for them once and names what comes with them", async () => {
  known("a.a", "a.b", "a.c", "a.d");
  const needs = { says: "No holdings are saved yet.", link: { text: "Save a portfolio", to: "/app/c/portfolio.save" } };
  put(<Panels panels={[panel("a.a", { title: "Your limits", given: () => null, needs }), panel("a.b"), panel("a.c", { title: "Holdings", given: () => null, needs }), panel("a.d", { title: "Filings", given: () => null, needs: { says: "This is read for Indian shares only." } })]} place={{ ...place, portfolio: "" }} />);
  await waitFor(() => expect(screen.getAllByRole("link", { name: "Save a portfolio" })).toHaveLength(1));
  expect(section("Your limits").textContent).toContain("With them this page also shows: holdings.");
  expect(section("Filings").textContent).toContain("Indian shares only");
  expect(await screen.findByText("Fine.")).toBeTruthy();
});
