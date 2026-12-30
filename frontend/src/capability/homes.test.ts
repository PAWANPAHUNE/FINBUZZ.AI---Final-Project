import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "vitest";
import { ASKS, homeOf, LOOKS } from "./homes";

const files = (at: string, end: string): string[] => readdirSync(at).flatMap((n) => { const p = join(at, n); return statSync(p).isDirectory() ? files(p, end) : p.endsWith(end) ? [p] : []; });

test("a service that a feature works out opens on the page of that feature, with what the address holds", () => {
  expect(homeOf("risk.position_size")).toBe("/app/portfolio/size");
  expect(homeOf("risk.true_cost", "?result=1")).toBe("/app/portfolio/size?result=1&look=risk.true_cost");
  expect(homeOf("risk.exposure", "?symbol=INFY")).toBe("");
  expect(homeOf("risk.switch")).toBe("/app/settings/stop");
  // Rules of another run go into a box that only the service's own page fills.
  expect(homeOf("backtest.run", "?rules=1")).toBe("");
});

test("each of these pages really has that look", () => {
  const pages = ["portfolio", "lab", "research"].flatMap((d) => files(`src/${d}`, "Page.tsx")).map((f) => readFileSync(f, "utf8")).join("\n");
  for (const id of Object.values(LOOKS).flat()) expect([id, pages.includes(`"${id}"`)]).toEqual([id, true]);
});

test("a service that asks a model is known here, so that it never starts by itself", () => {
  // Services in a file with a model call that make no call themselves.
  const CODE = new Set(["risk.position_size", "studio.write_skill", "screens.filter", "screens.measures", "macro.scenarios", "strategy.check", "portfolio.accounts", "portfolio.hidden", "portfolio.momentum", "portfolio.ideas", "portfolio.save_plan", "research.promises", "research.judge_promise"]);
  const asking = files("../src/finbuzz/services", ".py").map((f) => readFileSync(f, "utf8")).filter((t) => /ctx\.model\(|stated\.ask\(|opponent\.argue\(/.test(t));
  const ids = asking.flatMap((t) => [...t.matchAll(/id="([a-z]+\.[a-z_]+)"/g)].map((m) => m[1]!));
  expect(ids.length).toBeGreaterThan(8);
  expect(ids.filter((id) => !ASKS.has(id) && !CODE.has(id))).toEqual([]);
});
