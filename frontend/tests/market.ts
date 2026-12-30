import { spawn, type ChildProcess } from "node:child_process";
import { once } from "node:events";
import path from "node:path";
import { test } from "@playwright/test";

const READY_MS = 90_000;

/** A Finbuzz with a made-up market and a person with made-up records (made_up.py), for the journeys of
 *  one file. `beside`: how far its port stands from the first, so that two files never meet. */
export function madeUpMarket(beside: number): void {
  const port = Number(process.env.FINBUZZ_TEST_PORT ?? 8733) + beside;
  test.use({ baseURL: `http://127.0.0.1:${port}` });
  let server: ChildProcess;
  test.beforeAll(async () => {
    test.setTimeout(READY_MS);
    server = spawn(path.join(process.env.UV_PROJECT_ENVIRONMENT!, "bin", "python"), ["tests/made_up.py", "--port", String(port)], { stdio: ["ignore", "pipe", "pipe"] });
    let said = "";
    await new Promise<void>((ready, failed) => {
      const hear = (words: Buffer) => { said += words; if (said.includes("READY")) ready(); };
      server.stdout!.on("data", hear);
      server.stderr!.on("data", hear);
      server.on("exit", (code) => failed(new Error(`the made-up Finbuzz ended with ${code}: ${said.slice(-2000)}`)));
    });
  });
  test.afterAll(async () => {
    if (server.exitCode !== null) return;
    const gone = once(server, "exit");
    server.kill("SIGTERM");
    await gone;
  });
}
