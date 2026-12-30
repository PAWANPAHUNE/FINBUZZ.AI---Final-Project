import { expect, test } from "vitest";
import type { Today } from "../api/types";
import { closeLooks, done } from "./server";

const look = (rule: string, value: number, brings: Record<string, unknown>, opens: string): Today["look_at"][number] =>
  ({ rule, title: "INFY closed near your stop", why: "Long words.", figure: { label: "Room", value, unit: "%" }, limit: null, source: null, day: null, feature: "", opens, brings, button: "" });
const day = (more: Partial<Today>) => ({ look_at: [], since: [], more_since: 0, ...more }) as unknown as Today;

test("a stop that is close opens its idea, and one that is passed is left to the journal", () => {
  expect(closeLooks(day({ look_at: [look("near_stop", 2.1, { idea: "a-1" }, "journal.idea")] }))).toMatchObject([{ why: "2.10% above your stop", to: "/app/lab/journal?look=journal.idea&idea=a-1", own: true }]);
  expect(closeLooks(day({ look_at: [look("near_stop", -4, { idea: "a-1" }, "journal.idea")] }))).toEqual([]);
});

test("no amount goes into the address, and what the page finds itself is not told twice", () => {
  const tax = look("tax_from", 1200, { symbol: "M&M", quantity: "40", paid: "1300.00" }, "tax.if_i_sell");
  expect(closeLooks(day({ look_at: [look("over_limit", 57, { portfolio: "Main" }, "portfolio.health"), tax] }))).toMatchObject([{ to: "/app/c/tax.if_i_sell?symbol=M%26M", symbol: "M&M", own: false }]);
  expect(closeLooks(undefined)).toEqual([]);
});

test("nothing done is no line", () => {
  expect(done(day({}))).toEqual([]);
  expect(done(day({ since: [{ run: "r", title: "T", kind: "gym", state: "Done", at: "2026-12-26T10:00:00Z", says: "" }] }))).toHaveLength(1);
});
