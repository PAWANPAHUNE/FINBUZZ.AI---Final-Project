import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";
import type { Answer, Run } from "../api/types";
import { answered, known, made, place, put, table, world } from "../workspaces/world";
import { plotsOf } from "./ground";
import { Plots } from "./Plots";

const COLUMNS = ["Symbol", "Kind", "Quantity", "Value", "Share", "Gain on paper"];
const limits = (known: string, own = false) => ({ own_limits: own, limits: [{ label: "every single holding: at most 50%", status: Number(known) > 50 ? "broken" : "ok", known, worst: known, why: "", limit: { what: "one_holding", name: "", least: null, most: "50" } }] });
const before = answered("", {
  data: limits("60.00"), facts: [{ label: "Cash", value: "0.00", unit: "INR", how: "" }],
  tables: [table("Holdings", COLUMNS, ["INFY", "share", "40", "40000.00", "40.00", "-4760.00"], ["ITC", "share", "150", "60000.00", "60.00", "2527.50"], ["OLD", "share", "5", null, null, null]), table("Sectors", ["Sector", "Share"], ["cash", "0.00"])],
});
const after = answered("", {
  data: limits("45.00"), facts: [{ label: "Cash after it", value: "15000.00", unit: "INR", how: "" }],
  tables: [table("Holdings", COLUMNS, ["ITC", "share", "112", "45000.00", "45.00", "1895.00"], ["INFY", "share", "40", "40000.00", "40.00", "-4760.00"]), table("Sectors", ["Sector", "Share"], ["cash", "15.00"])],
});
const run = (work: Partial<Run>) => made("r1", "portfolio.health", {}, "2026-12-26T04:00:00Z", work);
const answerIn = (work: unknown) => (work as { result: { payload: Answer } }).result.payload;

test("the plots hold the figures of the table, the largest first, and the cash", () => {
  expect(plotsOf(answerIn(before))).toEqual([{ key: "ITC", share: 60, gain: 2527.5 }, { key: "INFY", share: 40, gain: -4760 }, { key: "Cash", share: 0, gain: 0 }]);
});

test("without WebGL it is a plan; keys read each plot; what has no price is named", async () => {
  known("portfolio.what_if");
  put(<Plots answer={answerIn(before)} run={run(before)} place={place} />);
  const land = screen.getByRole("slider", { name: "What you own, by holding" });
  expect(land.getAttribute("aria-valuetext")).toBe("ITC: 60% of your money, ₹2,527.50 above what you paid");
  expect(document.body.textContent).toContain("It reaches over the fence: a limit many people use is 50% for one holding.");
  expect(document.body.textContent).toContain("because a price is missing: OLD");
  land.focus();
  await userEvent.keyboard("{ArrowRight}");
  await userEvent.keyboard("{ArrowRight}");
  await waitFor(() => expect(land.getAttribute("aria-valuetext")).toBe("INFY: 40% of your money, ₹4,760 below what you paid"));
});

test("a change is worked out by the service, once, when the hand rests, and the ground follows", async () => {
  known("portfolio.what_if");
  world.work = () => after;
  put(<Plots answer={answerIn(before)} run={run(before)} place={place} />);
  await userEvent.selectOptions(screen.getByLabelText(/Try a change/), "ITC");
  const many = screen.getByLabelText("Shares to buy or sell");
  await userEvent.clear(many);
  await userEvent.type(many, "-38");
  await waitFor(() => expect(document.body.textContent).toContain("ITC: 45% of your money"), { timeout: 3000 });
  expect(document.body.textContent).toContain("No holding is over 50%");
  await waitFor(() => expect(document.body.textContent).toContain("₹15,000"));
  expect(world.started.filter((s) => s.capability === "portfolio.what_if").at(-1)!.given).toEqual({ portfolio: place.portfolio, changes: [{ symbol: "ITC", quantity: -38 }] });
  expect(world.started.length).toBeLessThanOrEqual(2);
});
