import { expect, it } from "vitest";
import type { RunLine } from "../api/types";
import { saysOf, triedOf } from "./tries";

const line = (id: string, title: string, more: Partial<RunLine> = {}) => ({ id, title, status: "done", has_answer: true, mission: null, created_at: "2026-12-30T04:00:00+05:30", ...more }) as RunLine;

it("counts a job that was given again once, and shows the try with an answer", () => {
  const jobs = triedOf([line("c", "My trades", { status: "cancelled", has_answer: null }), line("b", "My trades"), line("a", "My trades"), line("x", "What does a loan cost? Take 20 years.")]);
  expect(jobs.map((j) => [j.run.id, j.others.length, j.name])).toEqual([["b", 2, "My trades"], ["x", 0, "What does a loan cost?"]]);
  expect(saysOf(jobs, 0)).toBe("2 jobs, given 4 times. Each has an answer.");
});
it("does not call a job answered that was stopped", () => {
  const jobs = triedOf([line("a", "One"), line("b", "Two", { status: "cancelled", has_answer: null })]);
  expect(saysOf(jobs, 0)).toBe("2 jobs. 1 of them has an answer.");
  expect(saysOf(triedOf([line("b", "Two", { status: "failed", has_answer: null })]), 0)).toBe("1 job. None has an answer.");
});
it("calls a ready job by its short name, and a job at work comes first", () => {
  const jobs = triedOf([line("a", "Look at my trades and …", { mission: "my-trades" }), line("b", "Look at my trades and …", { mission: "my-trades", status: "running", has_answer: null })], new Map([["my-trades", "What my trades say"]]));
  expect(jobs).toHaveLength(1);
  expect([jobs[0]!.name, jobs[0]!.run.id]).toEqual(["What my trades say", "b"]);
  expect(saysOf(jobs, 0)).toBe("One job is at work now.");
});
