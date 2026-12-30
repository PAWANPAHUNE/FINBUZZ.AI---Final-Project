import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Approval, Run } from "../api/types";
import { AskPage } from "../ask/AskPage";
import { GymPage } from "../gym/GymPage";
import { ApprovalsPage } from "./ApprovalsPage";
import { left } from "./approvals";
import { RunPage } from "./RunPage";
import { endedOf, RunsPage } from "./RunsPage";
import { Stage } from "./stage";

beforeEach(() => { Element.prototype.scrollIntoView = vi.fn(); });
afterEach(() => vi.unstubAllGlobals());

const inHours = (h: number) => new Date(Date.now() + h * 3_600_000).toISOString();
const asks = (more: Partial<Approval> = {}): Approval => ({ id: "a1", run_id: "r1", action: "x", says: "Save “Mother” as a portfolio", given: { name: "Mother", rows: [{ symbol: "INFY", quantity: "60" }] }, asked_at: inHours(-1), expires_at: inHours(47), ...more });
/** The card with the question; the page around it is an article too. */
const cardOf = async () => (await screen.findByRole("button", { name: "Yes, do exactly this" })).closest("article")!;
const text = () => document.body.textContent!.replace(/\s+/g, " ");

it("says how long a question still lives, never more than that", () => {
  const from = Date.UTC(2026, 11, 26, 6, 0), at = (ms: number) => left(new Date(from + ms).toISOString(), from);
  expect([172_799_000, 90_000 * 60, 60_000, 30_000, -1].map(at)).toEqual(["1 day 23 hours", "1 hour 30 minutes", "1 minute", "less than a minute", ""]);
});

it("a question shows every value, hides no sign, and is no link", async () => {
  const stage = new Stage("ask");
  stage.waiting = [asks({ says: "Save <b>it</b>", given: { text: "pay\u202e000,1", url: "javascript:alert(1)", nothing: null } })];
  stage.show(<ApprovalsPage />);
  const card = await cardOf();
  expect(card.textContent).toContain("Save <b>it</b>");
  expect(card.textContent).toContain("pay[U+202E]000,1");
  expect(card.textContent).toContain("nothingnot given");
  expect(within(card).getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual(["/app/runs/r1"]);
});

it("a question that got too old or was answered elsewhere can no longer be pressed", async () => {
  const stage = new Stage("ask");
  stage.waiting = [asks({ expires_at: inHours(-0.01) })];
  const page = stage.show(<ApprovalsPage />);
  expect(await screen.findByText("Nobody answered in time, so it was not done.")).toBeDefined();
  for (const b of within(await cardOf()).getAllByRole("button")) expect((b as HTMLButtonElement).disabled).toBe(true);
  page.unmount();
  stage.waiting = [asks()];
  stage.refuse["/api/approvals/a1"] = { status: 409, detail: "answered already" };
  stage.show(<ApprovalsPage />);
  fireEvent.click(await screen.findByRole("button", { name: "Yes, do exactly this" }));
  expect(await screen.findByText(/This press changed nothing/)).toBeDefined();
  expect(text()).not.toContain("You said yes");
});

it("an exam and an improvement show their own results", async () => {
  const stage = new Stage("none").finished();
  stage.now = { ...stage.now, kind: "exam", reason: "", result: { results: [{ task_class: "extract", model: "m", passed: false, scores: { right: 3, of: 9 } }] } as unknown as Run["result"] };
  const page = stage.show(<RunPage />, `/app/runs/${stage.now.id}`, "/app/runs/:id");
  expect(await screen.findByText("Not passed")).toBeDefined();
  expect(text()).not.toContain("There is no answer");
  page.unmount();
  stage.now = { ...stage.now, kind: "improve", result: { tasks: [{ means: "Reading notices", why: "It got better", learning: { base: 0.5, inv: 0.625 }, ledger: { tries: 4, proposals: 2 }, lessons_used: [] }] } as unknown as Run["result"] };
  stage.show(<RunPage />, `/app/runs/${stage.now.id}`, "/app/runs/:id");
  expect(await screen.findByText("62.5%")).toBeDefined();
});

it("a workflow at work shows the steps that have not begun", async () => {
  const stage = new Stage("ask");
  const flow = { steps: [{ id: "size", uses: "a.b", says: "Work out the size" }, { id: "news", uses: "c.d", says: "Read the news" }] };
  stage.now = { ...stage.now, kind: "workflow", ref: "w", input: { workflow: flow, given: { symbol: "INFY" } }, steps: [{ ...stage.tape.last.steps[0]!, key: "flow:size", kind: "tool", name: "size", request: { uses: "a.b" }, response: { status: "done", title: "Position size", answer: { headline: "63 shares", facts: [], tables: [] }, sources: [] } }] };
  stage.show(<RunPage />, `/app/runs/${stage.now.id}`, "/app/runs/:id");
  expect(await screen.findByText("Read the news")).toBeDefined();
  expect(text()).toContain("not started: Read the news");
  expect(text()).toContain("63 shares");
});

it("somebody else's run is not there", async () => {
  const stage = new Stage("ask");
  stage.show(<RunPage />, "/app/runs/other", "/app/runs/:id");
  expect(await screen.findByText("This could not be read.")).toBeDefined();
});

it("a refused task says why, keeps what was typed, and starts nothing", async () => {
  const stage = new Stage("ask");
  stage.other["/api/gym/efforts?agent=master-orchestrator"] = { efforts: Object.fromEntries(["quick", "normal", "deep"].map((e) => [e, { calls: 12, tokens: 80000, minutes: 15, helpers: 0 }])) };
  stage.refuse["/api/gym"] = { status: 422, detail: "a private file needs a private agent" };
  stage.show(<GymPage />, "/app/agents", "/app/agents");
  const box = await screen.findByRole("textbox", { name: "What should be done?" }) as HTMLTextAreaElement;
  fireEvent.change(box, { target: { value: "Read my statement" } });
  expect(await screen.findByText("At most 12 model calls, 80,000 tokens, 15 minutes")).toBeDefined();
  fireEvent.click(screen.getByRole("button", { name: "Start" }));
  expect(await screen.findByText(/a private file needs a private agent/)).toBeDefined();
  expect(box.value).toBe("Read my statement");
  expect(stage.sent.map((s) => s.body)).toEqual([{ task: "Read my statement", effort: "normal", agent: "master-orchestrator", engine: "auto", programs: false, files: [], limits: [] }]);
});

it("a question is sent as it was ticked, and only its run goes into the address", async () => {
  const stage = new Stage("plain").finished();
  stage.other["POST /api/runs"] = { id: stage.now.id };
  const { router } = stage.show(<AskPage />, "/app/ask", "/app/ask");
  fireEvent.change(await screen.findByRole("textbox", { name: "Your question" }), { target: { value: " What is a bond? " } });
  fireEvent.click(screen.getByRole("checkbox", { name: /Only explain/ }));
  fireEvent.click(screen.getByRole("button", { name: "Ask" }));
  await waitFor(() => expect(router.state.location.search).toBe(`?result=${stage.now.id}`));
  expect(stage.sent[0]!.body).toEqual({ question: "What is a bond?", deep: false, plain: true, files: [] });
  expect(await screen.findByText(/Nothing was looked up for this answer/)).toBeDefined();
  fireEvent.click(screen.getByRole("button", { name: "It is right" }));
  expect(await screen.findByText(/You marked it/)).toBeDefined();
  expect(stage.sent.at(-1)).toMatchObject({ path: `/api/gym/${stage.now.id}/mark`, body: { good: true, right_answer: "" } });
});

it("the list of runs can be narrowed, and an empty kind says so", async () => {
  const stage = new Stage("ask");
  const line = { id: "1", kind: "gym", ref: "", title: "A task", status: "cancelled", state: "Stopped", has_answer: false, reason: "", reason_code: "", resume_at: null, created_at: inHours(-2), seconds: "2.5", models: null };
  stage.other["/api/runs"] = { runs: [line] };
  stage.show(<RunsPage />, "/app/harness/runs", "/app/harness/runs");
  expect((await screen.findByRole("link", { name: /A task/ })).getAttribute("href")).toBe("/app/agents/1");
  stage.other["/api/runs?kind=service"] = { runs: [] };
  fireEvent.click(screen.getByRole("button", { name: "Services" }));
  expect(await screen.findByText("Nothing here yet.")).toBeDefined();
});

it("all runs stand as one row of bars that the keyboard passes by, and one at work says so once", async () => {
  const stage = new Stage("ask");
  const line = (n: number, more = {}) => ({ id: `${n}`, kind: "service", ref: "", title: `Service ${n}`, status: "done", state: "Done", has_answer: true, reason: "", reason_code: "", resume_at: null, created_at: inHours(-n), seconds: `${n}`, models: null, ...more });
  stage.other["/api/runs"] = { runs: [line(0, { status: "running", state: "Working", has_answer: false, seconds: null }), line(1, { status: "failed", state: "Failed", has_answer: false }), ...[2, 3, 4, 9].map((n) => line(n))] };
  stage.show(<RunsPage />, "/app/harness/runs", "/app/harness/runs");
  const row = await screen.findByRole("figure", { name: /How long each took/ });
  expect([...row.querySelectorAll("i")].map((i) => i.dataset.is)).toEqual(["done", "done", "done", "done", "failed", "open"]);
  expect([...row.querySelectorAll("a")].every((a) => a.tabIndex === -1)).toBe(true);
  expect(row.textContent).toContain("The longest took 9");
  expect(screen.getByRole("link", { name: /Service 0/ }).textContent?.match(/working/gi)).toHaveLength(1);
});

it("a question without its values says so, and does not claim there are none", async () => {
  const stage = new Stage("ask");
  stage.waiting = [asks({ given: {} })];
  stage.show(<ApprovalsPage />);
  expect(await screen.findByText(/This question came without its values/)).toBeDefined();
});

it("words brought along for asking again fill the form, and leave the browser's history", async () => {
  const stage = new Stage("ask");
  const { router } = stage.show(<AskPage />, "/app/ask", "/app/ask");
  const box = async () => (await screen.findByRole("textbox", { name: "Your question" }) as HTMLTextAreaElement).value;
  expect(await box()).toBe("");
  // The page is open already when "Ask this again" is pressed.
  for (const question of ["What is a bond?", "What is a share?"]) {
    await act(() => router.navigate("/app/ask", { state: { again: { question } } }));
    await waitFor(async () => expect(await box()).toBe(question));
    expect(router.state.location.state).toBeNull();
  }
});

it("an answer in Hindi says what could not be checked, and one in English does not", async () => {
  const stage = new Stage("plain").finished(), payload = stage.now.result!.payload as { text: string };
  const page = stage.show(<RunPage />, `/app/runs/${stage.now.id}`, "/app/runs/:id");
  expect(await screen.findByRole("heading", { name: "The answer" })).toBeDefined();
  expect(text()).not.toContain("This answer is not in English");
  page.unmount();
  stage.now = { ...stage.now, result: { ...stage.now.result!, payload: { ...payload, text: "Aapko kul ₹1,50,000 dena hoga." } } };
  stage.show(<RunPage />, `/app/runs/${stage.now.id}`, "/app/runs/:id");
  expect(await screen.findByText(/This answer is not in English/)).toBeDefined();
});

it("a table in a question says how much it holds, and a single row reads as names and values", async () => {
  const stage = new Stage("ask");
  stage.waiting = [asks({ given: { rows: [{ name: "INFY", quantity: "10" }, { name: "TCS", quantity: "5" }], sources: [{ dataset: "your file", rights: { store: true } }] } })];
  stage.show(<ApprovalsPage />);
  const card = await cardOf();
  expect(within(card).getByText("2 rows, 2 columns")).toBeDefined();
  expect(within(card).getAllByRole("table")).toHaveLength(1);
  expect(card.textContent).toContain("rightsstore yes");
});

it("all runs: what failed and what found no answer is counted, neither is passed over", () => {
  const ended = (status: string, state: string) => ({ status, state }) as never;
  expect(endedOf([ended("done", "Done"), ended("done", "No answer"), ended("failed", "Failed")])).toBe("Of the newest 3, 1 failed and 1 found no answer. Each says why.");
  expect(endedOf([ended("done", "Done")])).toBe("The newest 1, and none failed.");
});
