import { spawn, type ChildProcess } from "node:child_process";
import { once } from "node:events";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { complaints, noBarrier, signIn } from "./help";

// These journeys need a market and a person with records, so they have a Finbuzz of their own.
// Every price, event, holding and note in it is made up, and the pages say so.
const PORT = Number(process.env.FINBUZZ_TEST_PORT ?? 8733) + 10;
const READY_MS = 90_000;
test.use({ baseURL: `http://127.0.0.1:${PORT}` });
// The graphics chip where there is one: the stand-in of a browser without it is ten times slower.
if (process.platform === "darwin") test.use({ launchOptions: { args: ["--use-angle=metal", "--enable-gpu"] } });

let server: ChildProcess;
test.beforeAll(async () => {
  test.setTimeout(READY_MS);
  server = spawn(path.join(process.env.UV_PROJECT_ENVIRONMENT!, "bin", "python"), ["tests/made_up.py", "--port", String(PORT)], { stdio: ["ignore", "pipe", "pipe"] });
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

const main = (page: Page) => page.getByRole("main");
const panel = (page: Page, name: string) => main(page).getByRole("group", { name, exact: true });
/** Nothing is being read or worked out any more. */
const settled = async (page: Page) => {
  await expect(main(page).getByRole("heading", { level: 1 })).toBeVisible();
  await expect(main(page).locator(".loading")).toHaveCount(0, { timeout: 20_000 });
  // Words that still come into focus are pale for a moment.
  await page.waitForTimeout(900);
};
/** How many lines in the colour of "yours" go through most of the width of the price chart. */
const ownLevels = (page: Page) => panel(page, "Your trades on its chart").getByRole("slider").evaluate((box) => {
  const probe = document.createElement("canvas").getContext("2d")!;
  probe.fillStyle = getComputedStyle(document.documentElement).getPropertyValue("--chart-yours").trim();
  probe.fillRect(0, 0, 1, 1);
  const want = probe.getImageData(0, 0, 1, 1).data;
  const plot = [...box.querySelectorAll("canvas")].sort((a, b) => b.width * b.height - a.width * a.height).slice(0, 2);
  const lines = new Set<number>();
  for (const canvas of plot) {
    const { data, width, height } = canvas.getContext("2d")!.getImageData(0, 0, canvas.width, canvas.height);
    for (let y = 0; y < height; y++) {
      let own = 0;
      for (let i = y * width * 4; i < (y + 1) * width * 4; i += 4) {
        if (data[i + 3]! > 200 && [0, 1, 2].every((c) => Math.abs(data[i + c]! - want[c]!) < 8)) own++;
      }
      // The lines are broken ones, and two rows of dots belong to one line.
      if (own > width * 0.4) lines.add(Math.round(y / 6));
    }
  }
  return lines.size;
});

test("the morning: what the day did, what to look at, and one of them on its share with the level on the chart", async ({ page }) => {
  const heard = complaints(page);
  await signIn(page);
  await page.goto("/app");
  await expect(main(page).getByRole("heading", { level: 1 })).toContainText("What did the day do to my money?");
  // Each holding hangs as a drop that leads to its share, and at most three things want a look.
  await expect(main(page).getByRole("link", { name: /of your money$/ })).toHaveCount(8, { timeout: 20_000 });
  const look = main(page).getByRole("region", { name: "What to look at" });
  await expect(look.getByRole("link")).toHaveCount(3);
  await look.getByRole("link", { name: /INFY|Infosys/ }).first().click();
  await expect(page).toHaveURL("/app/research/share/INFY");
  await expect(main(page).getByRole("heading", { level: 1, name: "INFY" })).toBeVisible();
  await settled(page);
  await main(page).getByRole("button", { name: "More", exact: true }).click();
  await main(page).getByRole("button", { name: "My trades on its chart" }).click();
  await settled(page);
  // Entry, stop and target: the made-up prices end today, so the figures are others each day.
  await expect(panel(page, "Your trades").getByRole("table")).toContainText(/₹[\d,]+₹[\d,]+₹[\d,]+/, { timeout: 20_000 });
  // On the canvas: three lines in the colour of what is the person's own. It is not bought yet, so
  // the planned entry stands there with the stop and the target.
  await expect.poll(() => ownLevels(page)).toBe(3);
  expect(heard).toEqual([]);
});

test("memory: eight kinds, and a note is found by a word", async ({ page }) => {
  await signIn(page);
  await page.goto("/app/harness/memory");
  await main(page).getByRole("button", { name: "Eight kinds of memory" }).click();
  await expect(main(page).getByRole("table", { name: "Eight kinds of memory" }).getByRole("row")).toHaveCount(9);
  await main(page).getByLabel("Find a note").fill("losing");
  await main(page).getByRole("button", { name: "Find it" }).click();
  await expect(main(page).getByRole("table", { name: /Found for/ })).toContainText("I never add to a losing trade");
  await expect(page).toHaveURL("/app/harness/memory");
});

for (const [width, height] of [[1440, 900], [360, 780]] as const) {
  test(`orders are stopped in two presses from any page at ${width}`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await signIn(page);
    await page.goto("/app/research/market");
    // On a phone the switch stands behind "More", which is a press of its own.
    if (width === 360) await page.getByRole("button", { name: "More" }).click();
    await page.getByRole("link", { name: "Stop switch" }).click();
    await main(page).getByRole("button", { name: "Yes, stop all orders" }).click();
    await expect(main(page).getByRole("status")).toContainText("All orders are stopped.");
    await page.reload();
    await expect(main(page)).toContainText("Orders are stopped.");
  });
}

const PAGES = {
  day: "/app", market: "/app/research/market", share: "/app/research/share/ITC", choose: "/app/research/share", portfolio: "/app/portfolio", strategies: "/app/lab/test", practice: "/app/lab/practice",
  memory: "/app/harness/memory", improve: "/app/harness/improvement", settings: "/app/settings", models: "/app/harness/models", sources: "/app/settings/sources", schedules: "/app/settings/schedules",
  stop: "/app/settings/stop", health: "/app/settings/health", keys: "/app/settings/vault",
};
for (const [width, height, look] of [[1440, 900, "light"], [768, 1024, "dark"], [360, 780, "light"], [360, 780, "dark"]] as const) {
  test(`no barrier in any workspace at ${width} in ${look}`, async ({ page }) => {
    test.setTimeout(150_000);
    const heard = complaints(page);
    await page.emulateMedia({ colorScheme: look });
    await page.setViewportSize({ width, height });
    await signIn(page);
    for (const [name, at] of Object.entries(PAGES)) {
      await test.step(name, async () => {
        await page.goto(at);
        await settled(page);
        await noBarrier(page);
        expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), name).toBeLessThanOrEqual(0);
      });
    }
    expect(heard).toEqual([]);
  });
}

test("a person with nothing saved is told how to begin, on every page, and nothing looks broken", async ({ page }) => {
  const heard = complaints(page);
  await signIn(page, "ravi@example.com");
  for (const at of ["/app", "/app/portfolio", "/app/harness/memory", "/app/lab/test"]) {
    await page.goto(at);
    await settled(page);
    await expect(main(page).getByRole("alert")).toHaveCount(0);
    await expect(main(page)).not.toContainText(/could not be read|No answer\. No answer/);
    await noBarrier(page);
  }
  await page.goto("/app");
  await expect(main(page).getByRole("button", { name: "Look round" })).toBeVisible();
  await expect(main(page).getByRole("link", { name: "Begin with my own" })).toHaveAttribute("href", "/app/c/portfolio.save");
  expect(heard).toEqual([]);
});

test("an address that leads nowhere says so", async ({ page }) => {
  await signIn(page);
  for (const [at, says] of [["/app/w/nothing", /no page|not here|nothing/i], ["/app/research/share/%3Cb%3E", /no symbol of a share/], ["/app/settings/nothing", /no page|not here|nothing/i]] as const) {
    await page.goto(at);
    await expect(main(page)).toContainText(says);
  }
});
