import { expect, test } from "vitest";
import type { Answer } from "../api/types";
import { carefulWith } from "./Answered";

const of = (more: object = {}) => ({ status: "ok", reason_code: "", output_class: "explanation", text: "It costs 10.", ...more }) as unknown as Answer;
test.each([
  ["gym", of(), {}, ""],
  ["gym", of({ status: "stale" }), { qualified: false }, "old figures"],
  ["gym", of({ status: "partial", reason_code: "budget" }), {}, "limit"],
  ["gym", of(), { qualified: false }, "exam"],
  ["gym", of({ output_class: "security_opinion" }), { qualified: true }, "opinion"],
  ["ask", of(), {}, "Nothing was looked up"],
  ["ask", of(), { qualified: false }, "Nothing was looked up, and this model has not passed"],
] as const)("%s: one line, the gravest first", (kind, answer, about, says) => {
  const line = carefulWith({ kind }, answer, about);
  expect(line).toContain(says);
  expect(line.split(" ").length).toBeLessThanOrEqual(16);
});
