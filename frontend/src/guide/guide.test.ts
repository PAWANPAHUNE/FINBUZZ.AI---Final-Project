import { existsSync, globSync, readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { describe, expect, test } from "vitest";
import { ROLES } from "./behind";
import { FEATURES, KEYS } from "./features";
import { PLACES } from "./places";
import type { FeatureGuide } from "./shape";

// Held against the code itself, so that no line outlives what it describes.
const ROOT = resolve(process.cwd(), "..");
const CODE = join(ROOT, "src/finbuzz");
const read = (path: string) => readFileSync(join(CODE, path), "utf8");

/** The names a file gives to its texts: `A = "x"` and `A, B = "x", "y"`. */
function constants(text: string): Map<string, string> {
  const pairs = [...text.matchAll(/^([A-Z_]+(?:, [A-Z_]+)*) = ("[^"\n]+"(?:, "[^"\n]+")*)$/gm)];
  return new Map(pairs.flatMap(([, names, values]) => {
    const said = [...values!.matchAll(/"([^"]+)"/g)].map((m) => m[1]!);
    return names!.split(", ").map((name, n): [string, string] => [name, said[n] ?? ""]);
  }));
}

/** Every service in the code: id to title. */
function catalogue(): Map<string, string> {
  const found = new Map<string, string>();
  for (const file of globSync("**/*.py", { cwd: CODE })) {
    const text = read(file);
    for (const [, head] of text.matchAll(/^@capability\(\n?([\s\S]*?)\n?\)(?:\s*#.*)?\n(?:def|class|@)/gm)) {
      const id = /\bid=(?:"([^"]+)"|([A-Z_]+))/.exec(head!), title = /\btitle="([^"]+)"/.exec(head!);
      const named = id?.[1] ?? constants(text).get(id?.[2] ?? "");
      if (named && title) found.set(named, title[1]!);
    }
  }
  return found;
}
const SERVICES = catalogue();

// What a person reads, and what only a program needs.
const FOR_PROGRAMS = new Set(["key", "id", "typed", "into", "opens", "needs", "samples", "address", "features", "engine", "right", "works", "sees", "effort", "word"]);
function* sentences(part: unknown, at = ""): Generator<[string, string]> {
  if (typeof part === "string") {
    for (const one of part.split(/(?<=[.?!])\s+(?=\S)/)) yield [at, one];
  } else if (part && typeof part === "object") {
    for (const [name, inner] of Object.entries(part)) if (!FOR_PROGRAMS.has(name)) yield* sentences(inner, `${at}.${name}`);
  }
}
const spoken = [...sentences(FEATURES, "features"), ...sentences(PLACES, "places")];

test("the test finds the services of the code", () => {
  const written = globSync("**/*.py", { cwd: CODE }).reduce((n, f) => n + (read(f).match(/^@capability\(/gm)?.length ?? 0), 0);
  expect(SERVICES.size).toBe(written);
  expect(SERVICES.size).toBeGreaterThan(250);
});

test("the seventeen features are here, in the order of the list that the app and the film share", () => {
  const list = readFileSync(join(ROOT, "docs/handover/jobs/core-features.yaml"), "utf8");
  expect(FEATURES.map((f) => f.key)).toEqual([...list.matchAll(/^- key: (\w+)$/gm)].map((m) => m[1]));
  expect(Object.keys(KEYS)).toHaveLength(17);
});

describe.each(FEATURES.map((f) => [f.key, f] as const))("%s", (_, f: FeatureGuide) => {
  const { behind } = f;

  test("every service exists and carries its own title", () => {
    for (const s of behind.services) expect([s.id, SERVICES.get(s.id)]).toEqual([s.id, s.name]);
    for (const id of [...f.next.map((n) => n.opens), ...f.agent.needs]) expect(SERVICES.has(id), id).toBe(true);
  });

  test("it is complete", () => {
    const walk = (part: unknown, at: string): void => {
      if (typeof part === "string") expect(part.trim(), at).not.toBe("");
      else if (part && typeof part === "object") Object.entries(part).forEach(([k, v]) => walk(v, `${at}.${k}`));
    };
    walk(f, f.key);
    expect(f.question.endsWith("?")).toBe(true);
    for (const some of [f.give, f.get, f.limits, behind.services, behind.sources, behind.checks, behind.context.goes, behind.context.keptBack, f.agent.needs]) expect(some.length).toBeGreaterThan(0);
    expect(f.steps.length).toBeGreaterThanOrEqual(3);
    expect(f.steps.length).toBeLessThanOrEqual(4);
    expect(f.limits.length).toBeLessThanOrEqual(2);
    expect(f.next.length).toBeGreaterThanOrEqual(2);
    expect(f.next.length).toBeLessThanOrEqual(3);
  });

  test("what comes next exists, takes something along and is not itself", () => {
    for (const n of f.next) {
      expect(n.key).not.toBe(f.key);
      expect(KEYS[n.key].behind.services.map((s) => s.id)).toContain(n.opens);
      expect(n.brings.length).toBeGreaterThan(0);
    }
  });

  test("the task holds the words that a person changes", () => {
    for (const c of f.agent.change) expect(f.agent.task).toContain(c.word);
    // A judgement needs figures, so it is offered apart where the agent sees only names.
    if (f.agent.sees === "figures") expect(f.agent.withFigures).toBeNull();
  });

  test("its address is one of the server", () => {
    const [, path] = behind.address.starts.split(" ");
    if (f.key === "gym") expect(read("web/gym.py")).toContain(`@router.post("${path}"`);
    else {
      expect(read("web/api.py")).toContain('@router.post("/capabilities/{capability_id}/runs"');
      expect(behind.services.map((s) => `/api/capabilities/${s.id}/runs`)).toContain(path);
    }
    expect(behind.address.reads).toBe("GET /api/runs/{run_id}");
  });

  test("the right of each source is the one in the list of sources", () => {
    const list = read("data/sources.yaml");
    for (const s of behind.sources) {
      if (s.id === "rulebook") { expect(read("data/rulebook.py")).toMatch(/ai_process=True/); continue; }
      const block = new RegExp(`^${s.id}:\\n((?: .*\\n)+)`, "m").exec(list)?.[1] ?? "";
      expect(block, s.id).not.toBe("");
      if (s.id === "you") continue; // Each file and note carries its own right.
      expect([s.id, /^ {2}allowed: .*ai_process/m.test(block)]).toEqual([s.id, s.right === "model may read"]);
    }
  });

  test("no text offers a server for other programs: this Finbuzz has none", () => expect(JSON.stringify(behind)).not.toMatch(/\bMCP\b/i));
});

test("each role is as in its record", () => {
  for (const r of Object.values(ROLES)) {
    const record = read(`agents/roles/${r.id}.yaml`);
    expect(record).toContain(`name: ${r.name}\n`);
    expect(record).toContain(`engine: ${r.engine.toLowerCase()}\n`);
    expect(record).toContain(`budget: {calls: ${r.calls}, tokens: ${r.tokens}, minutes: ${r.minutes}}`);
  }
});

test("the six places hold every feature once", () => {
  expect(PLACES.map((p) => p.name)).toEqual(["Today", "Agents", "Research", "Portfolio", "Lab", "Harness"]);
  expect(PLACES.flatMap((p) => p.features).sort()).toEqual(Object.keys(KEYS).sort());
});

test("no sentence is longer than 22 words", () => {
  const long = spoken.filter(([, s]) => s.split(/\s+/).length > 22).map(([at, s]) => `${at} (${s.split(/\s+/).length}): ${s}`);
  expect(long).toEqual([]);
});

test("no name from the code and no word of the trade stands in a sentence for a person", () => {
  const code = /\w_\w|\b[a-z]+\.[a-z]+\b|[a-z][A-Z]|\/api|[{}`<>]|\b(?:null|JSON|API|payload|endpoint)\b/;
  const trade = /\b(?:VaR|RSI|ATR|HHI|P\/E|ROE|EBITDA|Sharpe|LTCG|STCG|OHLC|LLM|RAG|beta)\b/;
  const names = /\b(?:BusinessLine)\b/g;
  expect(spoken.filter(([, s]) => code.test(s.replace(names, "")) || trade.test(s))).toEqual([]);
});

test("nothing tells a person to buy, to sell or what a price will do", () => {
  const advice = /\b(?:you should (?:buy|sell|hold)|we recommend|(?:strong|good) buy|will (?:rise|fall|go up|go down)|guarantee|risk-free|sure profit)\b/i;
  expect(spoken.filter(([, s]) => advice.test(s))).toEqual([]);
});

// The samples come with the job `faces`. GUIDE_SAMPLES points to them until they are joined.
const samples = process.env.GUIDE_SAMPLES ?? "src/faces/samples";
test.skipIf(!existsSync(samples))("every figure of an example stands in its samples", () => {
  const there = new Set(readdirSync(samples));
  const figures = (text: string) => [...text.matchAll(/\d[\d,]*(?:\.\d+)?/g)].map((m) => m[0].replace(/,/g, "").replace(/\.$/, ""));
  const missing: string[] = [];
  for (const f of FEATURES) {
    // Some samples quote newspapers and a prospectus, so the public copy leaves them out.
    if (!f.helps.samples.every((s) => there.has(`${s}.json`))) continue;
    const known = figures(f.helps.samples.map((s) => readFileSync(join(samples, `${s}.json`), "utf8")).join(" ")).map(Number);
    for (const one of figures(f.helps.example)) {
      const places = one.split(".")[1]?.length ?? 0;
      if (!known.some((k) => k.toFixed(places) === one)) missing.push(`${f.key}: ${one}`);
    }
  }
  expect(missing).toEqual([]);
});
