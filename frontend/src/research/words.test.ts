import { describe, expect, it } from "vitest";
import type { Run } from "../api/types";
import { telling } from "./words";

const run = (id: string, status: Run["status"], payload?: object) => ({ id, status, result: payload ? { payload } : null }) as unknown as Run;
const answered = (id: string) => run(id, "done", { status: "ok", facts: [], tables: [] });

describe("the run the silver line speaks of", () => {
  it("is the one still at work, so that its steps are seen", () => {
    expect(telling([run("company", "running"), answered("look")])?.id).toBe("company");
  });

  it("is one that answered, never one that ended with nothing while another answered", () => {
    expect(telling([run("company", "failed"), answered("look"), undefined])?.id).toBe("look");
  });

  it("is any run when none answered", () => {
    expect(telling([undefined, run("look", "failed")])?.id).toBe("look");
    expect(telling([])).toBeUndefined();
  });
});
