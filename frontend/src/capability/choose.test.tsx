import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";
import type { Run } from "../api/types";
import { Choose, formLine, openPoints } from "./Choose";
import { nextSteps } from "./next";
import finished from "./samples/finished-rules.json";
import open from "./samples/open-points.json";
import tax from "./samples/tax.json";

// Both were answered by the real service in tests/serve.py; the model was a scripted one.
const OPEN = open as unknown as Run, FINISHED = finished as unknown as Run;
const points = openPoints(OPEN);
const button = (name: RegExp) => screen.getByRole("button", { name });
const show = () => button(/^Show the finished rules/) as HTMLButtonElement;

test("the open points are read from the answer, and only from this service", () => {
  expect(points.map((p) => p.id)).toEqual(["golden-cross", "sell"]);
  expect(openPoints(FINISHED)).toEqual([]);
  expect(openPoints(tax as unknown as Run)).toEqual([]);
  expect(openPoints({ ...OPEN, ref: "strategy.check" })).toEqual([]);
});

test("every reading is a button with its exact sentence, and none is pressed", () => {
  render(<Choose points={points} onChosen={vi.fn()} />);
  for (const p of points) {
    const group = screen.getByRole("group", { name: new RegExp(p.what, "i") });
    expect(within(group).getAllByRole("button")).toHaveLength(p.choices.length + Number(p.may_leave));
    for (const c of p.choices) expect(group.textContent).toContain(c.says);
  }
  expect(document.querySelectorAll('[aria-pressed="true"]')).toHaveLength(0);
  expect(show().disabled).toBe(true);
});

test("the choices are sent as lines, once all of them and their figures are there", async () => {
  const user = userEvent.setup(), onChosen = vi.fn(async () => {});
  render(<Choose points={points} onChosen={onChosen} />);
  await user.click(button(/^50 days over 200 days ?The/));
  await user.click(button(/^A fixed stop/));
  expect(show().disabled).toBe(true);
  await user.type(screen.getByRole("textbox"), " 8 ");
  expect(screen.getByRole("status").textContent).toBe("");
  await user.click(show());
  expect(onChosen).toHaveBeenCalledExactlyOnceWith(["golden-cross: 50-over-200", "sell: stop 8"]);
});

test("the opposite of the rule to buy is another sentence for each reading of it", async () => {
  const user = userEvent.setup();
  render(<Choose points={points} onChosen={vi.fn()} />);
  const says = () => button(/^When the reason to buy is gone/).textContent;
  await user.click(button(/^50 days over 200 days ?The/));
  const first = says();
  expect(first).toContain("over 200 days");
  await user.click(button(/^20 days over 50 days/));
  expect(says()).not.toBe(first);
  expect(says()).toContain("over 20 days is below the average of the close over 50 days");
});

test("a refusal of the server stands in words, and the choices stay", async () => {
  const user = userEvent.setup();
  render(<Choose points={points} onChosen={async () => { throw new Error("Finbuzz cannot be reached."); }} />);
  await user.click(button(/^50 days over 200 days ?The/));
  await user.click(button(/^When the reason to buy is gone/));
  await user.click(show());
  expect((await screen.findByRole("alert")).textContent).toContain("cannot be reached");
  expect(document.querySelectorAll('[aria-pressed="true"]')).toHaveLength(2);
});

test("the choices say which answer they belong to, and finished rules go on by the run alone", () => {
  expect(formLine(OPEN)).toEqual([expect.stringMatching(/^form: [0-9a-f]{10}$/)]);
  expect(nextSteps(OPEN).map((n) => n.text)).not.toContain("Save it");
  expect(nextSteps(FINISHED).slice(0, 2)).toEqual([
    { text: "Test it on past prices", to: `/app/c/backtest.run?rules=${FINISHED.id}` },
    { text: "Save it", to: `/app/c/strategy.save?rules=${FINISHED.id}` },
  ]);
});
