import { screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import type { Story } from "../run/harness";
import agent from "../run/samples/stories/agent.json";
import { Stage } from "../run/stage";
import { OneTask } from "./OneTask";

beforeEach(() => vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} }));

/** The story of a job under the number of the recorded run. */
function storyOf(stage: Stage, over: boolean): Story {
  const made = agent as unknown as Story;
  return {
    ...made, answer_refs: [], work: over ? made.work : made.work.slice(0, 2),
    run: { ...made.run, id: stage.now.id, title: "Compare two trades", over, status: over ? "done" : "running", finished_at: over ? made.run.finished_at : null },
  };
}

it("shows what came out when the job ends while one watches", async () => {
  const stage = new Stage("compare"), address = `/api/runs/${stage.now.id}/harness`;
  stage.now = { ...stage.now, status: "running", result: null };
  stage.other[address] = storyOf(stage, false);
  stage.show(<OneTask id={stage.now.id} />, "/", "*", 15_000);
  expect(await screen.findByRole("button", { name: "Stop" })).toBeDefined();
  await waitFor(() => expect(stage.ears.length).toBeGreaterThan(0));
  // It ends on the server; the page hears the whole story before the word that it is done.
  stage.finished();
  stage.other[address] = storyOf(stage, true);
  stage.say("harness", stage.other[address]);
  expect(await screen.findByRole("button", { name: "Read the whole answer" })).toBeDefined();
  await waitFor(() => expect(document.body.textContent).toMatch(/Delivery costs ₹[\d.,]+ in charges, intraday ₹[\d.,]+/));
  expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();
  // Who cannot see the picture hears it too.
  await waitFor(() => expect(screen.getAllByRole("status").map((e) => e.textContent).join(" ")).toContain("The answer is ready."));
});
it("says nothing by itself about a job that was over before", async () => {
  const stage = new Stage("compare");
  stage.other[`/api/runs/${stage.now.id}/harness`] = storyOf(stage, true);
  stage.show(<OneTask id={stage.now.id} />, "/", "*", 15_000);
  expect(await screen.findByRole("button", { name: "Read the whole answer" })).toBeDefined();
  expect(screen.queryAllByRole("status").map((e) => e.textContent).join("")).toBe("");
});
it("reads the answer again when an old reading of the run came last", async () => {
  const stage = new Stage("compare"), id = stage.now.id;
  stage.now = { ...stage.now, status: "running", result: null };
  stage.other[`/api/runs/${id}/harness`] = storyOf(stage, true);
  stage.show(<OneTask id={id} />, "/", "*", 15_000);
  expect(await screen.findByRole("button", { name: "Read the whole answer" })).toBeDefined();
  stage.finished();
  await waitFor(() => expect(document.body.textContent).toMatch(/Delivery costs ₹[\d.,]+ in charges/), { timeout: 3000 });
});
