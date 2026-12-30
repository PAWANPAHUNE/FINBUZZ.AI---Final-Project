import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Run, Step } from "../api/types";
import { RunLive } from "./RunLive";
import { Stage } from "./stage";

beforeEach(() => { Element.prototype.scrollIntoView = vi.fn(); });
afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers(); });

const steps = () => within(screen.getAllByRole("list")[0]!).getAllByRole("listitem").map((li) => li.textContent!);
/** What stands on the page, not what is said beside it to a screen reader. */
const SEEN = { ignore: "[role=status], [role=status] *" };
const opened = async (stage: Stage) => { await waitFor(() => expect(stage.ears.length).toBeGreaterThan(0)); };

it("a short question: each step as it comes, then the answer with its way to the step", async () => {
  const stage = new Stage("ask"), done = vi.fn();
  stage.show(<RunLive runId={stage.now.id} onDone={done} />);
  await opened(stage);
  await stage.play((e) => e.name === "step");
  await waitFor(() => expect(steps()[0]).toMatch(/^done: Looked through your notes/));
  expect(steps().at(-1)).toMatch(/^now: /);
  expect(done).not.toHaveBeenCalled();
  await stage.play();
  expect(await screen.findByRole("heading", { name: "The answer" })).toBeDefined();
  expect(done).toHaveBeenCalledTimes(1);
  // The steps stay where they were: the answer comes after them.
  const heads = screen.getAllByRole("heading").map((h) => h.textContent);
  expect(heads.indexOf("Steps")).toBeLessThan(heads.indexOf("The answer"));
  const link = screen.getByRole("link", { name: /₹1,50,000/ });
  fireEvent.click(link);
  const step = document.activeElement as HTMLElement;
  expect(step.tagName).toBe("LI");
  expect(step.textContent).toMatch(/Worked out 1500 \* 100/);
  fireEvent.click(screen.getByRole("button", { name: "Back to the answer" }));
  expect(document.activeElement).toBe(link);
});

it("twelve steps with a failed one and a question: the question stands in the run and names every value", async () => {
  const stage = new Stage("long");
  stage.show(<RunLive runId={stage.now.id} />);
  await opened(stage);
  await stage.play((e) => (e.data as Run).status === "paused");
  const asks = await screen.findByRole("article");
  expect(within(asks).getByText("Long loans cost more than they look")).toBeDefined();
  // Values that are not given are said too.
  const rows = [...asks.querySelectorAll("dl > div")].map((d) => d.textContent);
  expect(rows).toHaveLength(Object.keys(stage.tape.waiting[0]!.given).length);
  expect(rows).toContain("copied fromnot given");
  expect(screen.queryByRole("button", { name: "Go on now" })).toBeNull();
  expect(steps().filter((s) => s.startsWith("failed: "))).toHaveLength(1);
  fireEvent.click(within(asks).getByRole("button", { name: "Yes, do exactly this" }));
  await waitFor(() => expect(stage.sent).toEqual([{ method: "POST", path: `/api/approvals/${stage.tape.waiting[0]!.id}`, body: { yes: true } }]));
  expect(await screen.findByText(/You said yes/, SEEN)).toBeDefined();
  await waitFor(() => expect(document.activeElement!.textContent).toBe("Steps"));
  await stage.play();
  expect(await screen.findByRole("heading", { name: "The answer" })).toBeDefined();
  expect(screen.getByText("You said yes to this")).toBeDefined();
  expect(steps()).toHaveLength(stage.tape.last.steps.filter((s) => s.name !== "asked you").length);
});

it("a no: the run goes on and says that nothing was saved", async () => {
  const stage = new Stage("refused");
  stage.show(<RunLive runId={stage.now.id} />);
  await opened(stage);
  await stage.play((e) => (e.data as Run).status === "paused");
  fireEvent.click(within(await screen.findByRole("article")).getByRole("button", { name: "No" }));
  await waitFor(() => expect(stage.sent[0]?.body).toEqual({ yes: false }));
  expect(await screen.findByText(/It will not be done, and Finbuzz goes on/, SEEN)).toBeDefined();
  // A screen reader hears the answer that was given, not the question again.
  await waitFor(() => expect(screen.getAllByRole("status")[0]!.textContent).toMatch(/You said no/));
  await stage.play();
  expect(await screen.findByText("It was not saved, because you said no.")).toBeDefined();
  expect(steps().some((s) => s.startsWith("you said no: "))).toBe(true);
});

it("a question that nobody answered in time offers to go on, and never says that something was done", async () => {
  const stage = new Stage("refused");
  stage.show(<RunLive runId={stage.now.id} />);
  await opened(stage);
  stage.tape.waiting.length = 0;
  await stage.play((e) => (e.data as Run).status === "paused");
  expect(await screen.findByText("The question is no longer open.")).toBeDefined();
  fireEvent.click(screen.getByRole("button", { name: "Go on now" }));
  await waitFor(() => expect(stage.sent[0]?.path).toMatch(/\/resume$/));
});

it("a stop stops the run on the server, keeps its steps, and says that it cannot go on", async () => {
  const stage = new Stage("stopped");
  stage.show(<RunLive runId={stage.now.id} />);
  await opened(stage);
  await stage.play((e) => e.name === "step" && (e.data as Step).id === 38);
  fireEvent.click(screen.getByRole("button", { name: "Stop" }));
  await waitFor(() => expect(stage.sent).toEqual([{ method: "POST", path: `/api/runs/${stage.now.id}/cancel`, body: undefined }]));
  expect((screen.getByRole("button", { name: "Stopping" }) as HTMLButtonElement).disabled).toBe(true);
  await stage.play();
  expect(await screen.findByRole("heading", { name: "You stopped this" })).toBeDefined();
  expect(screen.queryByRole("button", { name: /Stop|Go on/ })).toBeNull();
  // The half sentence that was being written is gone, the saved steps are not.
  expect(screen.queryByText(/Being written/)).toBeNull();
  expect(steps().length).toBeGreaterThan(3);
  expect(screen.getByRole("link", { name: "Give this task again" })).toBeDefined();
});

it("a cut connection: says so, keeps the steps, and misses nothing", async () => {
  const stage = new Stage("long");
  stage.show(<RunLive runId={stage.now.id} />);
  await opened(stage);
  let seen = 0;
  await stage.play((e) => e.name === "step" && ++seen === 4);
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const ear = stage.ears[0]!;
  ear.readyState = Stage.CLOSED;
  ear.onerror!();
  expect(await screen.findByText(/The connection was lost. Reconnecting/)).toBeDefined();
  expect(steps().filter((s) => s.startsWith("done"))).toHaveLength(4);
  // Three more steps are saved while nobody listens.
  while (seen < 7) { const e = stage.tape.events[stage.at++]!; stage.keep(e); if (e.name === "step") seen++; }
  await vi.advanceTimersByTimeAsync(2100);
  expect(stage.ears).toHaveLength(2);
  stage.say("state", stage.now);
  await waitFor(() => expect(screen.queryByText(/Reconnecting/)).toBeNull());
  expect(steps().filter((s) => /^(done|failed)/.test(s))).toHaveLength(7);
});

it("a run that waits for a model goes on when asked, at the step where it stood", async () => {
  const stage = new Stage("waits");
  stage.show(<RunLive runId={stage.now.id} />);
  await opened(stage);
  await stage.play((e) => (e.data as Run).status === "paused");
  expect(await screen.findByText("Sonnet: the made-up model is switched off.")).toBeDefined();
  const before = steps().filter((s) => !s.startsWith("now: "));
  expect(before.length).toBeGreaterThan(5);
  fireEvent.click(screen.getByRole("button", { name: "Go on now" }));
  await waitFor(() => expect(stage.sent[0]?.path).toMatch(/\/resume$/));
  // It goes on and waits a second time: then the button is there again.
  stage.say("status", { status: "running", state: "Working", reason: "", reason_code: "", progress: "" });
  await screen.findByText("Working");
  stage.say("status", { status: "paused", state: "Waiting", reason: "still off", reason_code: "provider:setup", progress: "" });
  await waitFor(() => expect((screen.getByRole("button", { name: "Go on now" }) as HTMLButtonElement).disabled).toBe(false));
  // And when the page never saw it go on, it is there again after some seconds.
  vi.useFakeTimers({ shouldAdvanceTime: true });
  fireEvent.click(screen.getByRole("button", { name: "Go on now" }));
  await waitFor(() => expect(stage.sent).toHaveLength(2));
  expect((screen.getByRole("button", { name: "Go on now" }) as HTMLButtonElement).disabled).toBe(true);
  await act(() => vi.advanceTimersByTimeAsync(7000));
  expect((screen.getByRole("button", { name: "Go on now" }) as HTMLButtonElement).disabled).toBe(false);
  vi.useRealTimers();
  await stage.play();
  await screen.findByRole("heading", { name: "The answer" });
  expect(steps().slice(0, before.length)).toEqual(before);
});

it("text of a model is text: no tag, no link, and no half form", async () => {
  const stage = new Stage("ask");
  stage.show(<RunLive runId={stage.now.id} />);
  await opened(stage);
  await stage.play((e) => e.name === "step");
  stage.say("text", { whole: "<img src=x onerror=alert(1)> [press](https://bad.example) **now**" });
  expect(await screen.findByText("Being written, not checked yet")).toBeDefined();
  expect(document.querySelector("img, a[href*='bad.example']")).toBeNull();
  expect(screen.getByText(/<img src=x/)).toBeDefined();
  stage.say("text", { whole: "{\"thought\": \"I look" });
  await waitFor(() => expect(screen.queryByText("Being written, not checked yet")).toBeNull());
});

it("a finished run that is opened shows its answer first", async () => {
  const stage = new Stage("compare").finished();
  stage.show(<RunLive runId={stage.now.id} />);
  const heads = (await screen.findAllByRole("heading")).map((h) => h.textContent);
  expect(heads.indexOf("The answer")).toBeLessThan(heads.indexOf("How it was worked out"));
  expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();
  // A step opens to its full answer, with sources.
  const more = screen.getAllByText("Figures and sources")[0]!.closest("details")!;
  more.open = true;
  fireEvent(more, new Event("toggle"));
  await waitFor(() => expect(more.querySelector("dl.facts, table")).not.toBeNull());
});

it("no answer is said with its reason, and nothing stands in its place", async () => {
  const stage = new Stage("none").finished();
  stage.show(<RunLive runId={stage.now.id} />);
  expect(await screen.findByText(/The model gave no answer. What it worked out is in the steps. Nothing was made up/)).toBeDefined();
});

it("a service that takes a second stays small", async () => {
  const stage = new Stage("service");
  stage.show(<RunLive runId={stage.now.id} />);
  await opened(stage);
  expect(screen.queryByRole("article")).toBeNull();
  expect(document.querySelector(".margin")).toBeNull();
  expect(screen.getByRole("button", { name: "Stop" })).toBeDefined();
});

it("a screen reader hears the newest step at most every five seconds, and never the words as they are written", async () => {
  const stage = new Stage("long");
  stage.show(<RunLive runId={stage.now.id} />);
  await opened(stage);
  const heard: string[] = [];
  const voice = () => screen.getAllByRole("status")[0]!;
  new MutationObserver(() => heard.push(voice().textContent!)).observe(voice(), { childList: true, characterData: true, subtree: true });
  await stage.play((e) => (e.data as Run).status === "paused");
  await waitFor(() => expect(voice().textContent).toMatch(/Finbuzz waits for your yes or no/));
  // One step, then the question. Ten steps in between were too quick to be read out.
  expect(heard.length).toBeLessThanOrEqual(3);
  expect(document.querySelectorAll("[aria-live], [role=status]")).toHaveLength(1);
});

it("after a no a service ends, and the page does not promise more", async () => {
  const stage = new Stage("refused");
  stage.now = { ...stage.now, kind: "service" };
  stage.show(<RunLive runId={stage.now.id} />);
  await opened(stage);
  await stage.play((e) => (e.data as Run).status === "paused");
  fireEvent.click(within(await screen.findByRole("article")).getByRole("button", { name: "No" }));
  expect(await screen.findByText(/It will not be done, and the work ends here/, SEEN)).toBeDefined();
});

it("what the terms of a source do not allow to keep is not called stopped by the person", async () => {
  const stage = new Stage("compare").finished();
  const steps = stage.now.steps.map((s) => ({ ...s, request: {}, response: s.kind === "model" ? { text: "" } : {} }));
  stage.now = { ...stage.now, status: "cancelled", state: "No longer kept", reason_code: "not_kept", reason: "The terms of a source do not allow keeping its figures", result: null, steps } as Run;
  stage.show(<RunLive runId={stage.now.id} />);
  expect(await screen.findByRole("heading", { name: "No longer kept" })).toBeDefined();
  expect(screen.queryByText(/You stopped/)).toBeNull();
  expect(screen.getByText(/Steps with a lock were done/)).toBeDefined();
  expect(steps.length).toBeGreaterThan(0);
  expect(screen.queryByText("You said yes to this")).toBeNull();
});

it("a figure of a helper opens the closed step that holds it", async () => {
  const stage = new Stage("compare").finished();
  const at = stage.now.steps.findIndex((s) => (s.response as { results?: { ref: string }[] }).results?.some((r) => r.ref === "r3"));
  const inner = JSON.parse(JSON.stringify(stage.now.steps[at]).replaceAll('"r3"', '"h1.r1"')) as Step;
  inner.key = "turn:8:do:0:h:turn:1:do:0";
  const helper = { ...inner, id: 9002, key: "turn:8:do:0", name: "helper", request: { arguments: "{}" }, response: { told: { agent: "tax", says: "s", results: [{}] }, results: [{ ref: "h1.r1" }] } } as unknown as Step;
  const steps = [...stage.now.steps.slice(0, at), inner, helper, ...stage.now.steps.slice(at + 1).map((s) => JSON.parse(JSON.stringify(s).replaceAll("{{r3.", "{{h1.r1.")) as Step)];
  const payload = stage.now.result!.payload as { text: string };
  stage.now = { ...stage.now, steps, result: { ...stage.now.result!, payload: { ...payload, text: payload.text.replace("[r3]", "[h1.r1]") } } };
  stage.show(<RunLive runId={stage.now.id} />);
  const link = await screen.findByRole("link", { name: /₹3,120/ });
  fireEvent.click(link);
  await waitFor(() => expect(document.activeElement!.tagName).toBe("LI"));
  expect(document.activeElement!.closest("details")!.open).toBe(true);
  expect(document.activeElement!.textContent).toContain("₹3,120");
  fireEvent.click(screen.getByRole("button", { name: "Back to the answer" }));
  expect(document.activeElement).toBe(link);
});
