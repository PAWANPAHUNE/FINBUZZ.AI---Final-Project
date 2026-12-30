import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { beforeEach, expect, test, vi } from "vitest";
import type { Form, Run } from "../api/types";
import { answered, made, put, world } from "../workspaces/world";
import { useFeature } from "./useFeature";

const S = "market.breadth";
const form = { id: S, title: "Breadth", writes: false, slow: false, off: "", own_page: "", schema: {}, files: [], fields: [{ name: "index", path: "index", label: "Index", widget: "text", start: "NIFTY50" }] } as unknown as Form;
const ago = (s: number) => new Date(Date.now() - s * 1000).toISOString();
const keep = (id: string, title: string, headline: string, more: Partial<Run> = {}) => {
  world.runs.set(id, made(id, S, { index: "NIFTY500" }, ago(9000), { ...answered(headline), title, outdated: null, ...more }));
};
let events: Record<string, (event: { data: string }) => void>;

beforeEach(() => {
  world.services = [{ id: S, title: "", writes: false, fields: [] }];
  world.pages[`/api/forms/${S}?example=true`] = form;
  events = {};
  vi.stubGlobal("EventSource", class { static CLOSED = 2; readyState = 1; addEventListener(name: string, then: never) { events[name] = then; } close() {} });
  const usual = globalThis.fetch;
  vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
    if (path === `/api/runs?ref=${S}`) return Response.json({ runs: [...world.runs.values()].filter((r) => r.result).map((r) => ({ ...r, has_answer: true })).reverse() });
    if (path === `/api/forms/${S}`) {
      const run = `run-${world.started.push({ capability: S, given: JSON.parse(init!.body as string) as Record<string, unknown> })}`;
      world.runs.set(run, made(run, S, {}, ago(0), { ...world.work(S, {}), title: "Example: Breadth", outdated: null }));
      return Response.json({ id: run }, { status: 201 });
    }
    return usual(path, init);
  }));
});

function Page({ quiet = false }: { quiet?: boolean }) {
  const one = useFeature(S, { quiet });
  return <p data-testid="page">{one.answer?.headline ?? (one.waits ? "waits" : "empty")} | {one.old ? "old" : "new"} | {one.outdated} | {one.now} | {one.sent.index}</p>;
}
const page = () => screen.getByTestId("page").textContent;

test("the newest own answer stands there with its values, and nothing starts", async () => {
  keep("ex", "Example: Breadth", "The example.");
  keep("mine", "", "Mine.");
  put(<Page />);
  await waitFor(() => expect(page()).toBe("Mine. | new |  | mine | NIFTY500"));
  expect(world.started).toEqual([]);
});

test("a press that ends without an answer leaves the answer that stood there, and says it is the one before", async () => {
  keep("mine", "", "Of Wednesday.");
  world.work = () => ({ status: "failed", state: "failed", result: null, reason: "No prices could be had." });
  function Pressing() {
    const one = useFeature(S);
    return <><p data-testid="page">{one.answer?.headline ?? "none"} | {one.old ? "old" : "new"} | {one.error?.message}</p><button onClick={() => one.go({ index: "NIFTYBANK" })}>again</button></>;
  }
  put(<Pressing />);
  await waitFor(() => expect(page()).toContain("Of Wednesday. | new"));
  screen.getByText("again").click();
  await waitFor(() => expect(page()).toContain("No prices could be had."));
  expect(page()).toBe("Of Wednesday. | old | No prices could be had.");
});

test("one that no longer holds stays, the work on the newer one is shown, and that takes its place", async () => {
  keep("mine", "", "Of Wednesday.");
  world.old = ({ id }) => (id === "mine" ? "A newer trading day is over." : "");
  world.work = () => ({ status: "running", result: null });
  put(<Page />);
  await waitFor(() => expect(page()).toBe("Of Wednesday. | old |  | run-1 | NIFTY500"));
  Object.assign(world.runs.get("run-1")!, answered("Of Thursday."));
  events.done!({ data: "{}" });
  await waitFor(() => expect(page()).toContain("Of Thursday. | new |  | run-1"));
  expect(world.started).toHaveLength(1);
});

test("where a model takes part nothing is renewed, and the page says why the answer is old", async () => {
  keep("mine", "", "Of Wednesday.", { outdated: { code: "new_day", why: "A newer trading day is over.", since: "" } });
  world.old = () => "A newer trading day is over.";
  put(<Page quiet />);
  await waitFor(() => expect(page()).toBe("Of Wednesday. | new | A newer trading day is over. | mine | NIFTY500"));
  expect(world.started).toEqual([]);
  expect(world.asked.flat()).toEqual([{ capability: S, given: {}, any_values: true }]);
});

test("an example of an earlier day is worked out anew, one that still holds is not", async () => {
  keep("ex", "Example: Breadth", "The example.");
  const { unmount } = put(<Page />);
  await waitFor(() => expect(page()).toContain("The example. | new"));
  expect(world.started).toEqual([]);
  unmount();
  world.runs.get("ex")!.outdated = { code: "new_day", why: "A newer trading day is over.", since: "" };
  world.work = () => answered("The example of today.");
  put(<Page />);
  await waitFor(() => expect(page()).toContain("The example of today. | new"));
  expect(world.started).toHaveLength(1);
});

test("an example of this hour that is out of date already is not worked out again: no newer prices are to be had", async () => {
  keep("ex", "Example: Breadth", "The example.", { outdated: { code: "new_day", why: "A newer trading day is over.", since: "" }, finished_at: ago(600) });
  put(<Page />);
  await waitFor(() => expect(page()).toBe("The example. | new | A newer trading day is over. | ex | NIFTY500"));
  expect(world.started).toEqual([]);
});

test("shares that are brought along put the index of the form aside: the service takes one of the two", async () => {
  const symbols = { ...form.fields[0]!, name: "symbols", path: "symbols", label: "Symbols", start: "" };
  world.pages[`/api/forms/${S}?example=true`] = { ...form, fields: [...form.fields, symbols] };
  world.work = () => ({ status: "running", result: null });
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={[{ pathname: "/", state: { again: { symbols: "INFY\nITC" } } }]}><Page /></MemoryRouter></QueryClientProvider>);
  await waitFor(() => expect(world.started).toHaveLength(1));
  const { sent } = world.started[0]!.given as { sent: Record<string, string> };
  expect(sent.symbols).toBe("INFY\nITC");
  expect(sent.index ?? "").toBe("");
});

/* The second look of 30 December: a figure worked from example values is never the person's own. */

const box = (name: string, start: string) => ({ ...form.fields[0]!, name, path: name, label: name, start });
const withSaved = (mine: Record<string, string>, whole: boolean, held: Record<string, string> = {}) => ({ ...form, fields: [box("symbol", "INFY"), box("shares", "800"), box("spot", "1500")], mine, mine_whole: whole, held }) as unknown as Form;

function Shares() {
  const one = useFeature(S);
  return (
    <>
      <p data-testid="page">{one.answer?.headline ?? "none"} | {one.example ? "An example" : "own"} | {one.sent.symbol} {one.sent.shares} {one.sent.spot}</p>
      <button onClick={() => one.filling.put("symbol", "ITC")}>another share</button>
    </>
  );
}

test("the mark stays while something is typed that no answer knows yet", async () => {
  world.pages[`/api/forms/${S}?example=true`] = withSaved({}, false);
  keep("ex", "Example: Breadth", "The example.", { input: { given: {} } });
  put(<Shares />);
  await waitFor(() => expect(page()).toContain("The example. | An example"));
  screen.getByText("another share").click();
  await waitFor(() => expect(page()).toContain("ITC"));
  expect(page()).toContain("An example");
});

test("a new share takes no price and no number of the old one with it, only what one holds of it", async () => {
  world.pages[`/api/forms/${S}?example=true`] = withSaved({}, false, { ITC: "150" });
  keep("ex", "Example: Breadth", "The example.", { input: { given: {} } });
  put(<Shares />);
  await waitFor(() => expect(page()).toContain("INFY 800 1500"));
  screen.getByText("another share").click();
  await waitFor(() => expect(page()).toContain("ITC 150"));
  expect(page()).not.toContain("1500");
});

test("whoever saved their own holdings sees no example, and their values are worked out", async () => {
  world.pages[`/api/forms/${S}?example=true`] = withSaved({ symbol: "HDFCBANK", shares: "60", spot: "" }, true);
  keep("ex", "Example: Breadth", "The example.");
  world.work = () => answered("Of my own.");
  put(<Shares />);
  await waitFor(() => expect(world.started).toHaveLength(1));
  const { sent, example } = world.started[0]!.given as { sent: Record<string, string>; example?: boolean };
  expect(sent).toEqual({ symbol: "HDFCBANK", shares: "60" });
  expect(example).toBeFalsy();
  expect(page()).not.toContain("The example.");
});
