import { spawn, type ChildProcess } from "node:child_process";
import { once } from "node:events";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { complaints, noBarrier, signIn } from "./help";

// Portfolio and Lab as a person uses them. They need a market and a person with records, so they have a
// Finbuzz of their own.
// Every price, event, holding and note in it is made up, and the pages say so.
const PORT = Number(process.env.FINBUZZ_TEST_PORT ?? 8733) + 20;
const READY_MS = 90_000;
test.use({ baseURL: `http://127.0.0.1:${PORT}` });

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
const wide = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
/** The picture of the answer is there, and nothing is being worked out. */
const answered = async (page: Page) => {
  await expect(main(page).locator("figure").first()).toBeVisible({ timeout: 25_000 });
  await expect(main(page).locator("[data-old], .loading")).toHaveCount(0, { timeout: 25_000 });
};
/** A market day some weeks ago, as the date box takes it. */
const daysAgo = (days: number) => {
  const day = new Date(Date.now() - days * 86_400_000);
  while (day.getUTCDay() % 6 === 0) day.setUTCDate(day.getUTCDate() - 1);
  return day.toISOString().slice(0, 10);
};

test("the size of a trade goes on to its charges, and the values with it", async ({ page }) => {
  const heard = complaints(page), asked: string[] = [];
  page.on("request", (r) => asked.push(r.url()));
  await signIn(page);
  await page.goto("/app/portfolio/size");
  await answered(page);
  await main(page).getByLabel("Price at which you buy").fill("1234");
  await main(page).getByLabel("Price at which you give up").fill("1190");
  await main(page).getByRole("button", { name: "Work it out" }).click();
  await expect(page).toHaveURL(/result=/);
  await answered(page);
  await main(page).getByRole("link", { name: "See every charge" }).click();
  await expect(main(page).getByLabel("Price of the first order")).toHaveValue("1,234");
  await answered(page);
  // No amount of the person stands in an address.
  expect(asked.filter((url) => /1234|1190/.test(url))).toEqual([]);
  expect(heard).toEqual([]);
});

test("an idea is drawn while it is typed, and only a press writes it down", async ({ page }) => {
  await signIn(page);
  let sent = 0;
  page.on("request", (r) => { if (r.method() === "POST" && r.url().includes("/api/forms/")) sent++; });
  await page.goto("/app/lab/journal?look=journal.new_idea");
  await main(page).getByLabel("Share", { exact: true }).fill("SBIN");
  await main(page).getByLabel("Price at which you would buy").fill("800");
  await main(page).getByLabel("Price at which you give up").fill("760");
  await main(page).getByLabel("Your aim").fill("900");
  await main(page).getByLabel("Why it should work").fill("A made-up reason");
  await expect(main(page).locator("figure").first()).toContainText("₹760");
  expect(sent).toBe(0);
  await main(page).getByRole("button", { name: "Write it down" }).click();
  const mine = main(page).getByLabel("I looked at every value. They are mine."), done = main(page).getByText("Written down. Nothing is bought yet.");
  await expect(mine.or(done).first()).toBeVisible({ timeout: 20_000 });
  if (await mine.isVisible()) {
    await mine.check();
    await main(page).getByRole("button", { name: "Write it down" }).click();
  }
  await expect(done).toBeVisible({ timeout: 20_000 });
});

test("practice: a day of the past, an order, the next day, and it is held", async ({ page }) => {
  test.setTimeout(90_000);
  const heard = complaints(page);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await signIn(page);
  await page.goto("/app/lab/practice?new=1");
  await main(page).getByLabel("First evening").fill(daysAgo(90));
  await main(page).getByRole("button", { name: "Begin", exact: true }).click();
  const next = main(page).getByRole("button", { name: "Next day" });
  await expect(next).toBeVisible({ timeout: 25_000 });
  // Orders are stopped until a person allows them, on this very page.
  const allow = main(page).getByRole("button", { name: "Allow orders" });
  if (await allow.isVisible()) {
    await allow.click();
    await main(page).getByRole("button", { name: "Yes, do exactly this" }).click();
  }
  await main(page).getByLabel("Share", { exact: true }).selectOption("ITC");
  await main(page).getByLabel("Number of shares").fill("2");
  await main(page).getByLabel("Price at which you give up").fill("1");
  await main(page).getByLabel("Why", { exact: true }).fill("A base of four months (made up)");
  await main(page).getByRole("button", { name: "Place the order" }).click();
  await expect(main(page).getByText(/Buy 2 ITC/).first()).toBeVisible({ timeout: 25_000 });
  await noBarrier(page);
  await next.click();
  await expect(main(page).getByText(/2 ITC/).first()).toBeVisible({ timeout: 25_000 });
  expect(heard.filter((h) => !h.includes("422"))).toEqual([]);
});

test("what I own: a share is opened from its column, and nothing of the holdings stands in an address", async ({ page }) => {
  const asked: string[] = [];
  page.on("request", (r) => asked.push(r.url()));
  await signIn(page);
  await page.goto("/app/portfolio");
  await answered(page);
  await main(page).getByRole("button", { name: /^M&M/ }).click();
  await main(page).getByRole("button", { name: "Look at this share" }).click();
  await expect(page).toHaveURL("/app/research/share/M%26M");
  await expect(main(page).getByRole("heading", { level: 1 })).toBeVisible();
  expect(asked.filter((url) => /Made(%20|\+| )up|quantity|2588|649894/i.test(url))).toEqual([]);
});

test("practice: a hidden day tells nothing before its end", async ({ page }) => {
  test.setTimeout(120_000);
  const heard = complaints(page);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await signIn(page);
  await page.goto("/app/lab/practice?new=1&way=hidden");
  await main(page).getByRole("button", { name: "Begin", exact: true }).click();
  const next = main(page).getByRole("button", { name: "Next day" });
  await expect(next).toBeVisible({ timeout: 30_000 });
  await next.click();
  await answered(page);
  await main(page).getByRole("button", { name: "See the market that evening" }).click();
  await expect(main(page).getByRole("region", { name: "Shares of the index" })).toBeVisible({ timeout: 20_000 });
  // The time of the calculation, the year of the chart library and the name of another replay in the
  // list tell nothing. Every other date is a made-up one.
  const said = (await main(page).innerText()).replace(/Figures of \d+ \w{3} \d{4}|© \d{4}|Replay from \d+ \w{3} \d{4}/g, "");
  expect(said).not.toMatch(/INFY|HDFCBANK|SUNPHARMA|\b20[0-4]\d\b/);
  expect(said).toContain("2100");
  await main(page).getByRole("button", { name: "End this replay" }).click();
  await main(page).getByRole("button", { name: "End it and show me what it was" }).click();
  await main(page).getByRole("button", { name: "Yes, end it" }).click();
  await expect(main(page).getByText("This replay is over.")).toBeVisible({ timeout: 30_000 });
  await main(page).getByRole("button", { name: "More", exact: true }).or(main(page).getByRole("button", { name: "Each trade and why" })).first().waitFor();
  if (!(await main(page).getByRole("button", { name: "Each trade and why" }).isVisible())) await main(page).getByRole("button", { name: "More", exact: true }).click();
  await main(page).getByRole("button", { name: "Each trade and why" }).click();
  await expect(main(page)).toContainText("It really began on", { timeout: 20_000 });
  expect(heard).toEqual([]);
});

const PAGES = {
  own: "/app/portfolio", size: "/app/portfolio/size", cost: "/app/portfolio/size?look=risk.true_cost", build: "/app/portfolio/build", protect: "/app/portfolio/options", strategy: "/app/portfolio/options?look=options.strategy",
  expiry: "/app/portfolio/options?look=options.expiry", goals: "/app/portfolio/goals", sip: "/app/portfolio/goals?look=sums.sip", tax: "/app/portfolio/tax", compare: "/app/portfolio/tax?look=income.compare",
  test: "/app/lab/test", luck: "/app/lab/test?look=backtest.robust", tries: "/app/lab/test?look=backtest.evidence", practice: "/app/lab/practice",
  journal: "/app/lab/journal", idea: "/app/lab/journal?look=journal.new_idea", all: "/app/lab/journal?look=journal.results", habits: "/app/lab/journal?look=risk.trade_coach",
};
for (const [width, height] of [[1440, 900], [1280, 720], [390, 844]] as const) {
  test(`no barrier in Portfolio and Lab, and every picture is whole, at ${width}`, async ({ page }) => {
    test.setTimeout(150_000);
    const heard = complaints(page);
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.setViewportSize({ width, height });
    await signIn(page);
    for (const [name, at] of Object.entries(PAGES)) {
      await test.step(name, async () => {
        await page.goto(at);
        await answered(page);
        await expect(main(page).getByRole("heading", { level: 1 })).toHaveCount(1);
        await noBarrier(page);
        expect(await wide(page), name).toBeLessThanOrEqual(0);
      });
    }
    expect(heard).toEqual([]);
  });
}

test("a person with nothing saved finds every page filled with an example", async ({ page }) => {
  test.setTimeout(90_000);
  const heard = complaints(page);
  await signIn(page, "ravi@example.com");
  for (const at of Object.values(PAGES)) {
    await page.goto(at);
    await expect(main(page).getByRole("heading", { level: 1 })).toBeVisible();
    await expect(main(page).locator("figure, a, button").first()).toBeVisible();
    await expect(main(page).locator(".loading")).toHaveCount(0, { timeout: 20_000 });
    await expect(main(page)).not.toContainText("could not be read");
  }
  // The two checks are of a saved strategy. Who has none sees the recorded example, and no fault over it.
  for (const at of [PAGES.luck, PAGES.tries]) {
    await page.goto(at);
    await expect(main(page).getByText("A recorded example, not yours")).toBeVisible({ timeout: 20_000 });
    await page.waitForLoadState("networkidle");
    await expect(main(page).getByRole("alert")).toHaveCount(0);
  }
  expect(heard).toEqual([]);
});
