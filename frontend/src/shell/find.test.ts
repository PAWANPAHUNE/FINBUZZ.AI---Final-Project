import { expect, it } from "vitest";
import { placeOf } from "./menu";
import type { Capability, Service } from "../api/types";
import { find } from "./find";

const one = (id: string, title: string, does: string) => ({ id, title, does }) as Capability;
const services = [
  { name: "Risk", capabilities: [one("risk.position_size", "Position size", "How many shares fit your risk limit")] },
  { name: "Income", capabilities: [one("tax.india", "Tax in India", "What is left after tax")] },
  { name: "Data", capabilities: [one("memory.search", "Find in memory", "Looks through your notes")] },
] as Service[];

it("finds a service by the beginning of its words, the name first", () => {
  expect(find("posi si", services).map((f) => f.to)).toEqual(["/app/portfolio/size", "/app/c/risk.position_size"]);
  expect(find("tax", services).map((f) => f.name)).toEqual(["Tax", "Tax in India"]);
  expect(find("shares fit", services)[0]?.name).toBe("Position size");
});

it("finds pages, and the services of a place after its page", () => {
  expect(find("day", services)[0]?.to).toBe("/app");
  expect(find("remember", services).map((f) => f.to)).toEqual(["/app/harness/memory", "/app/c/memory.search"]);
});

it("finds nothing for nothing", () => {
  expect(find("  ", services)).toEqual([]);
  expect(find("zzz", services)).toEqual([]);
});

it.each([["/app", "Today"], ["/app/", "Today"], ["/app/agents/", "Agents"], ["/app/agents/r1", "Agents"], ["/app/c/tax.gains", "Harness"], ["/app/ask", undefined]])("%s belongs to %s", (path, place) =>
  expect(placeOf(path)?.name).toBe(place));
