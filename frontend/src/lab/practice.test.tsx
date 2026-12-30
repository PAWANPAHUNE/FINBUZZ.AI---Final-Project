// The page Practice, with answers that a real Finbuzz gave (samples/practice.json: real prices of
// 2020 and 2015 from Yahoo Finance, virtual money, only the charts and lists are shortened).
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, RouterProvider } from "react-router";
import { beforeEach, expect, test, vi } from "vitest";
import type { Approval, Chart, Run, RunLine } from "../api/types";
import { answerOf } from "../lib/answer";
import { answered, made, queries, world } from "../workspaces/world";
import { PracticePage } from "./PracticePage";
import type { Account } from "./practiceData";
import saved from "../workspaces/samples/practice.json";

// jsdom has no canvas. The charts are proved in the browser, in tests/workspaces.spec.ts.
vi.mock("../charts/ChartView", () => ({ ChartView: ({ chart }: { chart: Chart }) => <figure aria-label={chart.title}>up to {String(chart.x.at(-1))}</figure> }));

const real = structuredClone(saved) as unknown as Record<"accounts" | "market" | "share" | "account" | "day" | "stopped" | "review" | "told" | "form", Run>;
const [hidden, open] = (real.accounts.result as unknown as { payload: { data: { accounts: [Account, Account] } } }).payload.data.accounts;
const READS = ["practice.accounts", "practice.look", "practice.account", "practice.review"];
const WRITES = ["practice.open", "practice.next_day", "practice.catch_up", "practice.order", "practice.cancel", "practice.finish", "risk.allow_orders"];

const box = (path: string, widget: string, start: unknown) => ({ path, name: path, label: path, widget, start, empty: true });
const OPEN = { id: "practice.open", title: "Open a practice account", writes: true, slow: false, fields: [box("name", "text", ""), box("cash", "number", null), box("from_day", "date", null)] };

let accounts: Account[], stop: string, waiting: Approval[];
let sent: { capability: string; sent: Record<string, string> }[], decided: [string, boolean][];
let wrong: Record<string, { status: number; problems: { field: string; where: string; problem: string }[] }>;
let down: boolean;
/** How the services that write end. The others answer what was recorded. */
let ends: Record<string, (given: Record<string, unknown>) => Partial<Run>>;

const ended = (run: Run): Partial<Run> => ({ status: run.status, state: run.state, reason: run.reason, reason_code: run.reason_code, result: run.result });
const list = (all: Account[]): Partial<Run> => {
  const run = structuredClone(real.accounts);
  (run.result as unknown as { payload: { data: object } }).payload.data = { accounts: all };
  return ended(run);
};
const noAnswer = (reason: string): Partial<Run> => ({ status: "done", state: "No answer", reason, result: null });
/** The recorded day, some days further, as the server tells it. */
const further = (day: string, more: object = {}, about: object = {}): Partial<Run> => {
  const run = structuredClone(real.day) as unknown as { result: { payload: { facts: { label: string; value: unknown }[]; data: object } } };
  run.result.payload.facts.find((f) => f.label === "Finished up to")!.value = day;
  (run.result.payload.data as { replay: { evening: string } }).replay.evening = day;
  Object.assign(run.result.payload, { ...more, data: { ...run.result.payload.data, ...(more as { data?: object }).data } });
  Object.assign(run.result, about);
  return ended(run as unknown as Run);
};

beforeEach(() => {
  accounts = [open]; stop = "open"; waiting = []; sent = []; decided = []; wrong = {}; down = false; ends = {};
  world.services = [...READS.map((id) => ({ id, title: id, writes: false, fields: [] })), ...WRITES.map((id) => ({ id, title: id, writes: true, fields: [] }))];
  world.work = (id, given) => ends[id]?.(given) ?? ({
    "practice.accounts": () => list(accounts),
    "practice.look": () => ended(given.symbol ? real.share : real.market),
    "practice.account": () => ended(real.account),
    "practice.review": () => ended(given.account === hidden.id ? real.told : real.review),
    "practice.next_day": () => further("2020-04-22"),
  } as Record<string, () => Partial<Run>>)[id]?.() ?? answered("Done.");
  Element.prototype.scrollIntoView = vi.fn();
  vi.stubGlobal("EventSource", class { static CLOSED = 2; readyState = 1; addEventListener() {} close() {} });
  const usual = globalThis.fetch;
  vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
    if (down) throw new TypeError("Failed to fetch");
    if (path === "/api/shell") return Response.json({ stop, waiting: waiting.length });
    if (path === "/api/models") return Response.json({ worker_alive: true });
    const answer = /^\/api\/approvals\/(.+)$/.exec(path);
    if (answer) { decided.push([answer[1]!, (JSON.parse(init!.body as string) as { yes: boolean }).yes]); return Response.json({ ok: true }); }
    if (path === "/api/approvals") return Response.json({ waiting });
    const form = /^\/api\/forms\/([\w.]+)/.exec(path);
    if (form && init?.method !== "POST") return Response.json(form[1] === "practice.open" ? OPEN : real.form);
    if (form) {
      const id = form[1]!, typed = (JSON.parse(init!.body as string) as { sent: Record<string, string> }).sent;
      sent.push({ capability: id, sent: typed });
      const no = wrong[id];
      if (no) return Response.json({ detail: no.problems }, { status: no.status });
      const run = `form-${sent.length}`;
      const at = new Date().toISOString(), one = made(run, id, typed, at, world.work(id, typed));
      world.runs.set(run, one);
      // The list of runs tells the panels that a record was changed.
      world.recent = [{ ...one, has_answer: !!one.result } as unknown as RunLine, ...world.recent];
      return Response.json({ id: run }, { status: 201 });
    }
    return usual(path, init);
  }));
});

function show(at = "/app/lab/practice") {
  const router = createMemoryRouter([{ path: "/app/lab/practice", element: <PracticePage /> }, { path: "*", element: <p>Another page</p> }], { initialEntries: [at] });
  render(<QueryClientProvider client={queries()}><RouterProvider router={router} /></QueryClientProvider>);
  return router;
}
const user = userEvent.setup();
const press = async (name: string | RegExp) => user.click(await screen.findByRole("button", { name }));
const text = () => document.body.textContent!.replace(/\s+/g, " ");
const started = (id: string) => world.started.filter((s) => s.capability === id).map((s) => s.given);

/** The recorded replay, still hidden and still open. */
const HIDDEN = ((run) => { (run.result as unknown as { payload: { data: { replay: object } } }).payload.data.replay = { begins: "2020-03-02", evening: "2020-04-21", has_ended: false, is_hidden: true }; return run; })(structuredClone(real.review));
/** The same account, but of the days that come. */
const present = (run: Partial<Run>): Partial<Run> => {
  const one = structuredClone(run), data = (one.result as unknown as { payload: { data: Record<string, unknown> } }).payload.data;
  delete data.replay;
  return Object.assign(one, "open_orders" in data ? Object.assign(data, { kind: "own" }) && {} : {});
};

// ---------- The first time ----------

test("without an account three ways are offered beside a recorded film, and only a press opens one", async () => {
  accounts = [];
  show();
  for (const name of ["A day of the past", "A hidden day", "From today"]) expect(await screen.findByRole("link", { name })).toBeTruthy();
  expect(await screen.findByText("A recorded example, not yours")).toBeTruthy();
  expect(text()).toContain("that is not real");
  expect(sent).toEqual([]);
  expect(world.started.map((s) => s.capability)).toEqual(["practice.accounts"]);
});

test("a day of the past goes to the server, and the new replay opens", async () => {
  accounts = [];
  ends["practice.open"] = () => { accounts = [open]; return answered("Opened.", { data: { account: open.id } }); };
  const router = show();
  await press("Begin");
  expect(await screen.findByRole("button", { name: "Next day" })).toBeTruthy();
  expect(sent).toEqual([{ capability: "practice.open", sent: { from_day: "2020-03-02", cash: "500000" } }]);
  expect(router.state.location.search).toBe(`?account=${open.id}`);
});

test("a hidden day is asked for without naming one", async () => {
  accounts = [];
  show();
  await user.click(await screen.findByRole("link", { name: "A hidden day" }));
  await press("Begin");
  await waitFor(() => expect(sent).toEqual([{ capability: "practice.open", sent: { surprise: "on", cash: "500000" } }]));
});

test("a day that is refused says why, and the sentence stays", async () => {
  accounts = [];
  wrong["practice.open"] = { status: 422, problems: [{ field: "from_day", where: "From day", problem: "is a day that is still to come" }] };
  show();
  await press("Begin");
  expect((await screen.findByRole("alert")).textContent).toContain("is a day that is still to come");
  expect(screen.getByLabelText("First evening").getAttribute("aria-invalid")).toBe("true");
});

// ---------- The next day ----------

test("Next day works one day from the evening that is seen, and keeps the focus for the next press", async () => {
  show();
  const next = await screen.findByRole("button", { name: "Next day" });
  expect(text()).toContain("evening of 21 Apr 2020");
  next.focus();
  await user.keyboard("{Enter}");
  await waitFor(() => expect(text()).toContain("evening of 22 Apr 2020"));
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Next day" }));
  await user.keyboard("{Enter}");
  await waitFor(() => expect(started("practice.next_day")).toEqual([
    { account: open.name, after: "2020-04-21" }, { account: open.name, after: "2020-04-22" },
  ]));
});

test("two quick presses are one day", async () => {
  world.hold.add("practice.next_day");
  show();
  const next = await screen.findByRole("button", { name: "Next day" });
  await user.dblClick(next);
  await user.click(screen.getByRole("button", { name: "Five days" }));
  expect(started("practice.next_day")).toHaveLength(1);
  expect(next.getAttribute("aria-disabled")).toBe("true");
  expect((next as HTMLButtonElement).disabled).toBe(false);
});

test("a day that stopped says why, in the server's words", async () => {
  ends["practice.next_day"] = () => ended(real.stopped);
  show();
  await press("Until something happens");
  await waitFor(() => expect(text()).toContain("It stopped here: HDFCBANK closed at ₹895.35, at or below the ₹900 at which you wanted to give up"));
  expect(started("practice.next_day")[0]).toEqual({ account: open.name, after: "2020-04-21", until_something: true });
});

test.each([
  ["unnamed_split", "It really moved so much", { real_moves: ["ITC"] }],
  ["prices_not_there", "Go on without its price", { gone: ["ITC"] }],
])("a day that cannot go on (%s) offers the press that helps", async (code, button, more) => {
  ends["practice.next_day"] = (given) => ("real_moves" in given || "gone" in given ? further("2020-04-22")
    : further("2020-04-21", { data: { names: ["ITC"] }, headline: "It stopped here: ITC needs you." }, { status: "partial", reason_code: code }));
  show();
  await press("Next day");
  await press(new RegExp(button));
  await waitFor(() => expect(text()).toContain("evening of 22 Apr 2020"));
  expect(started("practice.next_day").at(-1)).toEqual({ account: open.name, after: "2020-04-21", ...more });
});

test("a day without an answer gives the reason, and the evening stays", async () => {
  ends["practice.next_day"] = () => noAnswer("the source does not answer. Try again later");
  show();
  await press("Next day");
  expect(await screen.findByText("The source does not answer. Try again later.")).toBeTruthy();
  expect(text()).toContain("evening of 21 Apr 2020");
  expect(screen.getByRole("button", { name: "Next day" }).getAttribute("aria-disabled")).toBe("false");
});

// ---------- The first yes ----------

test("while orders are stopped one press asks to allow them, and says that no broker is there", async () => {
  stop = "never set";
  ends["risk.allow_orders"] = () => ({ status: "paused", state: "Waits for your yes", reason_code: "approval" });
  waiting = [{ id: "yes-1", run_id: "form-1", action: "risk.allow_orders", says: "Allow orders?", given: { reason: "To practise with virtual money" }, asked_at: new Date().toISOString(), expires_at: new Date(Date.now() + 3_600_000).toISOString() } as Approval];
  show();
  expect(await screen.findByText(/virtual orders only: no broker is connected/)).toBeTruthy();
  await press("Allow orders");
  await press("Yes, do exactly this");
  expect(sent).toEqual([{ capability: "risk.allow_orders", sent: { reason: "To practise with virtual money" } }]);
  await waitFor(() => expect(decided).toEqual([["yes-1", true]]));
});

test("while a question to allow orders is still open, no second one is offered", async () => {
  stop = "never set";
  const at = new Date(Date.now() - 60_000).toISOString();
  world.runs.set("asked", made("asked", "risk.allow_orders", {}, at, { status: "paused", state: "Waits for your yes", reason_code: "approval", title: "Allow orders again" }));
  world.recent = [{ id: "asked", ref: "risk.allow_orders", title: "Allow orders again", status: "paused", reason_code: "approval", created_at: at, has_answer: false } as RunLine];
  waiting = [{ id: "yes-3", run_id: "asked", action: "risk.allow_orders", says: "Allow orders again?", given: { reason: "To practise with virtual money", version: 0 }, asked_at: at, expires_at: new Date(Date.now() + 3_600_000).toISOString() } as Approval];
  show();
  const question = await screen.findByRole("region", { name: "A question from before" });
  await within(question).findByRole("button", { name: "Yes, do exactly this" });
  expect(screen.queryByRole("button", { name: "Allow orders" })).toBeNull();
  expect(question.textContent).not.toMatch(/version/i);
});

test("a question that a ticket asked before is found again on the page", async () => {
  const at = new Date(Date.now() - 60_000).toISOString();
  world.runs.set("old", made("old", "practice.next_day", {}, at, { status: "paused", state: "Waits for your yes", reason_code: "approval", title: "Next day of a replay" }));
  world.recent = [{ id: "old", ref: "practice.next_day", title: "Next day of a replay", status: "paused", reason_code: "approval", created_at: at, has_answer: false } as RunLine];
  waiting = [{ id: "yes-2", run_id: "old", action: "practice.order", says: "Place the practice order to buy 30 INFY?", given: { symbol: "INFY" }, asked_at: at, expires_at: new Date(Date.now() + 3_600_000).toISOString() } as Approval];
  show();
  const question = await screen.findByRole("region", { name: "A question from before" });
  await user.click(await within(question).findByRole("button", { name: "No" }));
  await waitFor(() => expect(decided).toEqual([["yes-2", false]]));
});

// ---------- A share and an order ----------

const order = async () => { show(`/app/lab/practice?account=${open.id}&share=INFY`); await waitFor(() => expect((screen.getByLabelText("Share") as HTMLSelectElement).value).toBe("INFY")); };

test("a share of the market of that evening goes into the sentence, and its chart opens", async () => {
  show();
  await press("See the market that evening");
  const shares = await screen.findByRole("region", { name: "Shares of the index" });
  const second = within(shares).getAllByRole("button")[1]!, name = second.querySelector("strong")!.textContent!;
  await user.click(second);
  expect(await screen.findByRole("heading", { level: 2, name })).toBeTruthy();
  expect((screen.getByLabelText("Share") as HTMLSelectElement).value).toBe(name);
  await press("All shares");
  expect(await screen.findByRole("region", { name: "Shares of the index" })).toBeTruthy();
});

test("an order goes with the answers to the own rules, and its result stands below", async () => {
  ends["practice.order"] = () => answered("Buy 1,000 INFY waits for the next opening.", { facts: [{ label: "Check before the order", value: "allowed", unit: "", how: "" }] });
  await order();
  await user.clear(screen.getByLabelText("Number of shares"));
  await user.type(screen.getByLabelText("Number of shares"), "1000");
  await user.type(screen.getByLabelText("Price at which you give up"), "600");
  await user.type(screen.getByLabelText("Why"), "It held");
  await user.selectOptions(await screen.findByLabelText("I do not buy on news"), "followed");
  await press("Place the order");
  expect(await screen.findByText(/waits for the next opening/)).toBeTruthy();
  expect(text()).toContain("Check before the order: allowed.");
  expect(sent).toEqual([{ capability: "practice.order", sent: expect.objectContaining({ kind: "market", quantity: "1000", give_up: "600", why: "It held", "rules.no-news.answer": "followed", symbol: "INFY", side: "buy", account: open.name }) as unknown }]);
  // What was placed is not placed again by a second press.
  expect((screen.getByLabelText("Number of shares") as HTMLInputElement).value).toBe("");
});

test("a sale asks neither for a price to give up nor for the rules of a purchase", async () => {
  await order();
  await user.selectOptions(await screen.findByLabelText("I do not buy on news"), "followed");
  await user.selectOptions(screen.getByLabelText("Buy or sell"), "sell");
  expect(screen.queryByLabelText("Price at which you give up")).toBeNull();
  expect(screen.queryByLabelText("I do not buy on news")).toBeNull();
  await press("Place the order");
  await waitFor(() => expect(sent[0]?.sent).toMatchObject({ quantity: "10", symbol: "INFY", side: "sell", account: open.name }));
  expect(Object.keys(sent[0]!.sent).filter((k) => k.startsWith("rules") || ["give_up", "price", "market"].includes(k))).toEqual([]);
});

test("a fault stands at its word, what was typed stays, and a fault without a box is told too", async () => {
  wrong["practice.order"] = { status: 422, problems: [{ field: "quantity", where: "Quantity", problem: "must be a whole number" }, { field: "", where: "", problem: "orders are stopped" }] };
  await order();
  const box = screen.getByLabelText("Number of shares") as HTMLInputElement;
  await user.clear(box);
  await user.type(box, "2.5");
  await press("Place the order");
  await waitFor(() => expect(box.getAttribute("aria-invalid")).toBe("true"));
  expect(screen.getByRole("alert").textContent).toContain("must be a whole number.");
  expect(screen.getByRole("alert").textContent).toContain("orders are stopped.");
  expect(box.value).toBe("2.5");
});

test("an account in the US speaks of dollars", async () => {
  accounts = [{ ...open, market: "US" }];
  await order();
  expect(screen.getByRole("form").textContent).toContain("$");
});

// ---------- How it went, and the end ----------

test("the film stands beside the index, and each trade is behind a press", async () => {
  show();
  expect(await screen.findByText("The same money in the index")).toBeTruthy();
  expect(text()).toContain("You are ahead of the market");
  await press("More");
  await press("Each trade and why");
  expect(text()).toContain("the account lost 1.11%; the index lost 19.32%");
  expect(screen.queryByRole("heading", { name: "What was hidden" })).toBeNull();
});

test("a hidden replay says that its date is made up and ends only after a second press", async () => {
  accounts = [{ ...hidden, has_ended: false }];
  world.work = ((usual) => (id, given) => (id === "practice.review" ? ended(HIDDEN) : usual(id, given)))(world.work!);
  show();
  expect(await screen.findByText(/a made-up date/)).toBeTruthy();
  await press("More");
  await press("End this replay");
  await press("End it and show me what it was");
  expect(document.activeElement?.textContent).toBe("End this replay?");
  await press("No, go on");
  expect(started("practice.finish")).toEqual([]);
  await press("End it and show me what it was");
  await press("Yes, end it");
  await waitFor(() => expect(started("practice.finish")).toEqual([{ account: hidden.name }]));
});

test("a replay that ended tells the names and the time, and offers no further day", async () => {
  accounts = [hidden];
  show(`/app/lab/practice?account=${hidden.id}`);
  await press("More");
  await press("Each trade and why");
  expect(await screen.findByRole("heading", { name: "What was hidden" })).toBeTruthy();
  expect(text()).toContain("It really began on5 Oct 2015");
  expect(text()).toContain("Axis Bank Ltd.");
  expect(screen.queryByRole("button", { name: "Next day" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Place the order" })).toBeNull();
});

test("strategies and contests stay out of the list, and an account of the present has no next day", async () => {
  accounts = [{ ...open, id: "f", name: "A strategy", kind: "forward" }, { ...open, id: "m", name: "Main", kind: "own" }];
  world.work = ((usual) => (id, given) => (id === "practice.review" || id === "practice.account" ? present(usual(id, given)) : usual(id, given)))(world.work!);
  show();
  expect(await screen.findByText("Main")).toBeTruthy();
  await press("Bring it up to date");
  expect(text()).not.toContain("A strategy");
  expect(screen.queryByRole("button", { name: "Next day" })).toBeNull();
  await waitFor(() => expect(started("practice.catch_up")).toEqual([{ account: "Main" }]));
});

// ---------- When something is not there ----------

test("without a connection the page says so and offers to try again", async () => {
  down = true;
  show();
  const again = await screen.findByRole("button", { name: /again/i });
  down = false;
  await user.click(again);
  expect(await screen.findByText(open.name)).toBeTruthy();
});

test("a press that is lost with the connection says that nothing was started", async () => {
  show();
  const next = await screen.findByRole("button", { name: "Next day" });
  await waitFor(() => expect(screen.getByLabelText("Share")).toBeTruthy());
  down = true;
  await user.click(next);
  expect((await screen.findByText("Nothing was started.")).closest("[role=alert]")).toBeTruthy();
  expect(text()).toContain("evening of 21 Apr 2020");
});

test("a build without the service says so in one line", async () => {
  world.services = [];
  show();
  expect(await screen.findByText("This is not built into this Finbuzz yet.")).toBeTruthy();
});

test("a market that cannot be read leaves the account and the days in place", async () => {
  ends["practice.look"] = () => noAnswer("nobody has prices for that evening");
  show();
  await press("See the market that evening");
  expect(await screen.findByText(/Nobody has prices for that evening/)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Next day" })).toBeTruthy();
  await press("What the account holds");
  expect(await screen.findByRole("region", { name: "Shares held" })).toBeTruthy();
});

test("the recorded answers are those of the services", () => {
  for (const [name, run] of Object.entries(real)) if (name !== "form") expect(answerOf(run), name).toBeTruthy();
});
