// Records what the server sends while a run goes on, for the component tests of src/run.
//
//     alone.sh node frontend/tests/record.mjs [NAME ...]
//
// A Finbuzz of its own (serve.py), made-up models (scripts.py), the real engine, services and
// events. Each file in src/run/samples holds the events in their order, every step as /steps/{id}
// gave it, what waited for a yes, and the run at its end. Long prompts are cut, accounts are zeros.
import { spawn } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = join(HERE, "..", "src", "run", "samples");
const PORT = Number(process.env.FINBUZZ_TEST_PORT ?? 8741);
const HOME = `http://127.0.0.1:${PORT}`;
const NOBODY = "00000000-0000-0000-0000-000000000000";
const LOAN = "on ₹50,00,000 at 8.5%";
// name: [address, what is sent, what the person does]
const RUNS = {
  ask: ["/api/runs", { question: "What do 100 shares at 1,500 cost?" }],
  plain: ["/api/runs", { question: "What do 100 shares at 1,500 cost?", plain: true }],
  compare: ["/api/gym", { task: "Compare the cost of buying 100 shares for delivery and intraday, and the tax if I sell in 11 months" }],
  long: ["/api/gym", { task: `In twelve steps: a home loan ${LOAN} for 240 or 180 months, and keep the lesson`, limits: ["Only fixed rates"] }, "yes"],
  refused: ["/api/gym", { task: "Remember that long loans cost more than they look" }, "no"],
  stopped: ["/api/gym", { task: `Compare many loans ${LOAN}` }, "stop"],
  waits: ["/api/gym", { task: `Compare two loans ${LOAN} for 240 and 180 months. It waits` }, "go on"],
  hindi: ["/api/gym", { task: `मासिक किस्त क्या है: loan ${LOAN} for 240 months` }],
  none: ["/api/gym", { task: "Say no answer", effort: "quick" }],
  service: ["/api/capabilities/risk.position_size/runs", null],
};

const MOST_MS = 45_000;
let cookie = "";
async function call(path, body, method = body === undefined ? "GET" : "POST", signal) {
  const form = body instanceof URLSearchParams;
  const reply = await fetch(HOME + path, {
    method, signal, redirect: "manual",
    headers: { Origin: HOME, Cookie: cookie, ...(body && !form ? { "Content-Type": "application/json" } : {}) },
    ...(body === undefined ? {} : { body: form ? body : JSON.stringify(body) }),
  });
  if (reply.status >= 400) throw new Error(`${path}: ${reply.status} ${await reply.text()}`);
  return reply;
}
const json = async (...asked) => (await call(...asked)).json();

function clean(value) {
  if (Array.isArray(value)) return value.map(clean);
  if (typeof value !== "object" || value === null) return value;
  const cut = "messages" in value && "tools" in value ? { system: "", messages: [] } : {};
  return Object.fromEntries(Object.entries({ ...value, ...cut }).map(([k, v]) => [k, k === "tenant_id" || k === "user_id" ? NOBODY : clean(v)]));
}

async function* eventsOf(run) {
  const reply = await call(`${run}/events`, undefined, "GET", AbortSignal.timeout(MOST_MS));
  let held = "";
  for await (const piece of reply.body.pipeThrough(new TextDecoderStream())) {
    held += piece;
    for (let end; (end = held.indexOf("\n\n")) >= 0; held = held.slice(end + 2)) {
      const found = /^event: (\w+)\ndata: (.*)$/s.exec(held.slice(0, end));
      if (found) yield { name: found[1], data: JSON.parse(found[2]) };
    }
  }
}

async function record(name) {
  const [address, sent, does] = RUNS[name];
  const given = sent ?? { given: (await json(address.replace("/runs", ""))).example };
  const run = `/api/runs/${(await json(address, given)).id}`;
  const events = [], steps = {}, waiting = [];
  const began = performance.now();
  for await (const event of eventsOf(run)) {
    events.push({ ms: Math.round(performance.now() - began), ...event });
    if (event.name === "step") {
      steps[event.data.id] = await json(`${run}/steps/${event.data.id}`);
      if (does === "stop" && Object.keys(steps).length === 5) await call(`${run}/cancel`, {});
    }
    if (event.name === "status" && event.data.status === "paused") {
      if (does === "go on") await call(`${run}/resume`, {});
      for (const one of (await json("/api/approvals")).waiting) {
        waiting.push(one);
        await call(`/api/approvals/${one.id}`, { yes: does === "yes" });
      }
    }
    if (event.name === "done") break;
  }
  return clean({ events, steps, waiting, last: await json(run) });
}

const server = spawn("uv", ["run", "python", join(HERE, "serve.py"), "--port", String(PORT)], { stdio: "inherit" });
try {
  for (let n = 0; n < 240; n++) {
    if (await fetch(`${HOME}/health`).then((r) => r.ok, () => false)) break;
    await new Promise((r) => setTimeout(r, 250));
  }
  const into = await call("/sign-in", new URLSearchParams({ email: "founder@example.com", password: "correct horse battery staple" }));
  cookie = into.headers.getSetCookie().map((c) => c.split(";")[0]).join("; ");
  mkdirSync(OUT, { recursive: true });
  for (const name of process.argv.length > 2 ? process.argv.slice(2) : Object.keys(RUNS)) {
    const made = await record(name);
    writeFileSync(join(OUT, `${name}.json`), JSON.stringify(made));
    console.log(name, made.last.state, made.last.reason, Object.keys(made.steps).length, "steps", made.events.length, "events");
  }
} finally {
  server.kill("SIGTERM");
  await new Promise((r) => server.once("exit", r));
}
