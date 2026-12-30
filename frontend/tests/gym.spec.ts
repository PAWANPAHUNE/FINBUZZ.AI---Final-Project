import { expect, test, type Page } from "@playwright/test";
import { complaints, noBarrier, signIn } from "./help";

// The engine, the database and every figure are real; the models are written down (scripts.py) and
// the prices are made up. So this proves the page and the engine, never a model.
const SHOTS = process.env.FINBUZZ_SHOTS;
const TASK = "Compare the cost of buying 100 shares for delivery and intraday, and the tax if I sell in 11 months";
const NOTE = "Remember that long loans cost more than they look";
const SIZES = [[1440, 900], [1280, 720], [768, 1024], [390, 844]] as const;

const wide = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
const stage = (page: Page, name: string) => page.getByRole("main").getByRole("listitem").filter({ has: page.getByRole("button", { name: new RegExp(`^${name}`) }) });
const place = (page: Page, name: string) => page.getByRole("main").getByRole("button", { name: new RegExp(`^${name}`) }).first();
const clock = (page: Page) => page.getByRole("slider", { name: "The time in the replay" });
const read = (page: Page) => page.getByRole("button", { name: "Read the whole answer" });
const runOf = (page: Page) => /\/agents\/([0-9a-f-]{36})$/.exec(page.url())![1]!;
const saved = async (page: Page, run: string) => (await page.request.get(`/api/runs/${run}`)).json() as Promise<{ status: string; steps: { id: number; key: string; name: string }[] }>;
const shot = async (page: Page, name: string) => { if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` }); };

/** In your own words, by keyboard from the box on. */
async function give(page: Page, task: string): Promise<string> {
  await page.goto("/app/agents");
  await page.getByRole("button", { name: /own words$/ }).click();
  const box = page.getByRole("textbox", { name: "What should be done?" });
  await box.fill(task);
  await box.press("Control+Enter");
  await page.waitForURL(/\/app\/agents\/[0-9a-f-]{36}$/);
  return runOf(page);
}

for (const [width, height] of SIZES) {
  const seen = async (page: Page, name: string) => {
    /* Half under the bar of a phone, a button is measured as too small. */
    await page.locator(".either").first().evaluate((e) => e.scrollIntoView({ block: "center" }), undefined, { timeout: 300 }).catch(() => undefined);
    await noBarrier(page); expect(await wide(page), name).toBe(0); await shot(page, `gym-${name}-${width}`); };

  test(`somebody who opens it cold sees an agent at work at ${width}`, async ({ page }) => {
    const heard = complaints(page);
    await page.setViewportSize({ width, height });
    await signIn(page);
    await page.goto("/app/agents");
    // Within ten seconds an agent is at work, and it says that this is a replay and of which day.
    await expect(page.getByText(/^Replay of \d+ \w+ \d{4}/)).toBeVisible();
    const at = () => clock(page).inputValue().then(Number), first = await at();
    await expect.poll(at, { timeout: 10_000 }).not.toBe(first);
    await expect(page.getByText("Example", { exact: true })).toBeVisible();
    await seen(page, "cold");
    expect(heard).toEqual([]);
  });

  test(`a job is given, watched, read and marked at ${width}`, async ({ page }) => {
    const heard = complaints(page);
    await page.setViewportSize({ width, height });
    await signIn(page);
    await give(page, TASK);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(TASK);
    await expect(place(page, "True cost of a trade")).toBeVisible();
    await expect(page.getByRole("button", { name: "Stop", exact: true })).toBeVisible();
    await seen(page, "at-work");
    // It ends while one watches: the sentence comes by itself, without a reload.
    await expect(page.getByRole("main")).toContainText(/Delivery costs ₹[\d.,]+ in charges, intraday ₹[\d.,]+/);
    await expect(stage(page, "Checks")).toContainText("5 figures proven");
    await seen(page, "over");
    await read(page).click();
    const whole = page.getByRole("region", { name: "The whole answer" }), amounts = whole.locator(".written a.n");
    await expect(whole).toBeFocused();
    expect(await amounts.count()).toBeGreaterThanOrEqual(4);
    await seen(page, "whole");
    // A figure leads to its step in the picture.
    await amounts.first().click();
    await expect(page.getByRole("heading", { name: "True cost of a trade" })).toBeInViewport();
    await seen(page, "step");
    await whole.getByText("Was it right? Mark it").click();
    await page.getByRole("button", { name: "It is right" }).click();
    await expect(page.getByText("You marked it right.")).toBeVisible();
    expect(heard).toEqual([]);
  });
}

for (const [width, height] of [[1440, 900], [1280, 720], [1920, 1080]] as const) {
  test(`the whole picture stands above the bar for questions at ${width} by ${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await signIn(page);
    const free = async () => {
      const line = (await clock(page).boundingBox())!, bar = (await page.getByRole("search").or(page.locator("[data-rests], form:has(kbd)")).first().boundingBox())!;
      expect(line.y + line.height).toBeLessThanOrEqual(height);
      expect(line.y + line.height <= bar.y || line.x + line.width <= bar.x, `${JSON.stringify(line)} ${JSON.stringify(bar)}`).toBe(true);
    };
    await page.goto("/app/agents");
    await expect(clock(page)).toBeVisible();
    await free();
    await give(page, TASK);
    await expect(read(page)).toBeVisible({ timeout: 15_000 });
    await free();
  });
}

test("a replay by keyboard: hold it, go back, choose a speed, step through the figures", async ({ page }) => {
  await signIn(page);
  await give(page, TASK);
  await expect(read(page)).toBeVisible();
  const line = clock(page), long = Number(await line.getAttribute("max"));
  expect(Number(await line.inputValue())).toBeGreaterThan(long * 0.98);
  await line.focus();
  await page.keyboard.press("Home");
  await expect(stage(page, "Answer")).not.toContainText("Not complete");
  // Who will work stands there already, and says that it was not used yet.
  await expect(place(page, "True cost of a trade ?, not used yet")).toBeVisible();
  await expect(page.getByText(/^Replay of/)).toBeVisible();
  await page.getByRole("button", { name: "True speed" }).press("Enter");
  await expect(page.getByRole("button", { name: "True speed" })).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Go on", exact: true }).press("Enter");
  await expect(page.getByRole("button", { name: "Hold the replay" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Watch it again" })).toBeVisible({ timeout: 15_000 });
  const beads = page.getByRole("group", { name: /The figures of the answer/ }).getByRole("button");
  await beads.first().press("Enter");
  await expect(beads.first()).toHaveAttribute("aria-pressed", "true");
  await page.keyboard.press("ArrowRight");
  await expect(beads.nth(1)).toBeFocused();
  await expect(beads.nth(1)).toHaveAttribute("aria-pressed", "true");
  // Each stage opens what lies behind it, and closes it again.
  for (const name of ["Context", "Plan", "Work", "Checks", "Your yes", "Answer"]) {
    const press = stage(page, name).getByRole("button");
    await press.press("Enter");
    await expect(press).toHaveAttribute("aria-expanded", "true");
    await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
    await noBarrier(page);
    await press.press("Enter");
    await expect(press).toHaveAttribute("aria-expanded", "false");
  }
});

test("with less motion wished for, nothing plays by itself", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await signIn(page);
  await page.goto("/app/agents");
  await expect(page.getByRole("button", { name: "Watch it again" })).toBeVisible();
  const at = await clock(page).inputValue();
  await page.waitForTimeout(1500);
  expect(await clock(page).inputValue()).toBe(at);
});

test("a stop stops the work on the server and keeps what was done", async ({ page }) => {
  const heard = complaints(page);
  await signIn(page);
  const run = await give(page, "Compare many loans on ₹50,00,000 at 8.5%");
  await expect(stage(page, "Work")).toContainText(/[2-9] thoughts/);
  await page.getByRole("button", { name: "Stop", exact: true }).click();
  await expect(page.getByText("You stopped it", { exact: true })).toBeVisible();
  const then = await saved(page, run);
  expect(then.status).toBe("cancelled");
  await page.waitForTimeout(1500);
  expect((await saved(page, run)).steps).toHaveLength(then.steps.length);
  await expect(stage(page, "Answer")).toContainText("Stopped");
  await noBarrier(page);
  await shot(page, "gym-stopped");
  // The same words can be given again, and they are not in the address.
  await page.getByRole("link", { name: "Give it again" }).click();
  await expect(page.getByRole("textbox", { name: "What should be done?" })).toHaveValue("Compare many loans on ₹50,00,000 at 8.5%");
  expect(page.url()).toMatch(/\/app\/agents$/);
  expect(heard).toEqual([]);
});

test("a job that waits goes on where it stood", async ({ page }) => {
  await signIn(page);
  const run = await give(page, "Compare two loans of 240 and 180 months. It waits");
  await expect(page.getByText(/the made-up model is switched off/).first()).toBeVisible();
  await noBarrier(page);
  await shot(page, "gym-waits");
  const before = (await saved(page, run)).steps.map((s) => s.id);
  await page.getByRole("button", { name: "Go on now" }).click();
  await expect(read(page)).toBeVisible();
  const after = (await saved(page, run)).steps;
  // Nothing was done twice: the old steps stand, each key once.
  expect(after.slice(0, before.length).map((s) => s.id)).toEqual(before);
  expect(new Set(after.map((s) => s.key)).size).toBe(after.length);
  expect(after.filter((s) => s.name === "use")).toHaveLength(2);
});

for (const [width, height, yes] of [[1280, 720, false], [390, 844, false], [1440, 900, true], [390, 844, true]] as const) {
  test(`a ${yes ? "yes" : "no"} inside the run, by keyboard, at ${width}`, async ({ page }) => {
    const heard = complaints(page);
    await page.setViewportSize({ width, height });
    await signIn(page);
    await give(page, NOTE);
    const asks = page.getByRole("article").filter({ hasText: "wants to use" }).last();
    await expect(asks).toContainText("Long loans cost more than they look");
    await expect(asks).toContainText(/Ends .*, in 1 day 23 hours/);
    // Both answers are in sight without scrolling.
    const [y, n] = [asks.getByRole("button", { name: "Yes, do exactly this" }), asks.getByRole("button", { name: "No", exact: true })];
    await expect(y).toBeInViewport({ ratio: 1 });
    await expect(n).toBeInViewport({ ratio: 1 });
    await noBarrier(page);
    expect(await wide(page)).toBe(0);
    await shot(page, `gym-asks-${width}`);
    const press = yes ? y : n;
    for (let k = 0; k < 60 && !(await press.evaluate((e) => e === document.activeElement)); k++) await page.keyboard.press("Tab");
    await page.keyboard.press("Enter");
    await expect(stage(page, "Your yes")).toContainText(yes ? "You said yes" : "You said no");
    await expect(page.getByRole("main")).toContainText(yes ? "It is saved. From now on I think of it" : "It was not saved, because you said no.");
    await noBarrier(page);
    await shot(page, `gym-${yes ? "yes" : "no"}-${width}`);
    expect((await (await page.request.get("/api/approvals")).json()).waiting).toEqual([]);
    expect(heard).toEqual([]);
  });
}

test("what waits is also answered on its own page, and only by its owner", async ({ page, browser }) => {
  await signIn(page);
  const run = await give(page, "Remember this: long loans cost more than they look");
  await expect(page.getByRole("button", { name: "Yes, do exactly this" })).toBeVisible();
  const other = await browser.newContext(), ravi = await other.newPage();
  await signIn(ravi, "ravi@example.com");
  await ravi.goto("/app/approvals");
  await expect(ravi.getByText("Nothing. Without your yes, nothing of yours is changed.")).toBeVisible();
  await noBarrier(ravi);
  await ravi.goto(`/app/agents/${run}`);
  await expect(ravi.getByText("This could not be read.")).toBeVisible();
  await expect(ravi.getByRole("main")).not.toContainText("loans");
  await other.close();
  await page.goto("/app/approvals");
  await expect(page.getByRole("article").last()).toContainText("models may readno");
  await noBarrier(page);
  await page.getByRole("button", { name: "Yes, do exactly this" }).click();
  await expect(page.locator("p:focus")).toContainText("You said yes. Finbuzz does exactly this.");
  await page.getByRole("link", { name: "See how it goes on" }).click();
  await expect(stage(page, "Your yes")).toContainText("You said yes");
});

test("a reload in the middle shows the saved steps, and then it goes on", async ({ page }) => {
  await signIn(page);
  await give(page, "In twelve steps: a home loan for 240 or 180 months, and keep the lesson");
  await expect(stage(page, "Work")).toContainText(/[3-9] thoughts/);
  await page.reload();
  await expect(stage(page, "Work")).toContainText(/[3-9] thoughts/);
  await expect(page.getByRole("button", { name: "Yes, do exactly this" })).toBeVisible();
  // What failed is told where it happened.
  await stage(page, "Work").getByRole("button").press("Enter");
  await expect(page.getByRole("main")).toContainText("greater than or equal to 1");
  await noBarrier(page);
  await page.getByRole("button", { name: "Yes, do exactly this" }).click();
  await expect(read(page)).toBeVisible();
});

test("a workflow: what waits lists every row, a no saves nothing, a yes saves it", async ({ page }) => {
  const heard = complaints(page);
  await signIn(page);
  await page.goto("/app/harness/runs");
  const start = () => page.evaluate(async () => {
    const form = new FormData();
    form.set("file", new File(["Symbol,Quantity,Average price\nINFY,10,1500\nTCS,5,3000\n"], "made-up.csv", { type: "text/csv" }));
    const file = (await (await fetch("/api/files", { method: "POST", body: form })).json()) as { id: string };
    const made = await fetch("/api/workflows/portfolio-import/runs", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ given: { file: file.id, name: "Journey" } }) });
    return { run: ((await made.json()) as { id: string }).id, file: file.id };
  });
  for (const yes of [false, true]) {
    const { run, file } = await start();
    await page.goto(`/app/runs/${run}`);
    const asks = page.getByRole("article").filter({ hasText: "Every row is listed below" }).last();
    await expect(asks).toContainText("INFY");
    await expect(asks).toContainText("3000");
    await noBarrier(page);
    await shot(page, `workflow-asks-${yes}`);
    await asks.getByRole("button", { name: yes ? "Yes, do exactly this" : "No", exact: true }).click();
    await expect(stage(page, "Your yes")).toContainText(yes ? "You said yes" : "You said no");
    await expect(page.getByRole("heading", { name: "What you entered" })).toBeVisible();
    await noBarrier(page);
    await shot(page, `workflow-over-${yes}`);
    await page.evaluate((id) => fetch(`/api/files/${id}`, { method: "DELETE" }), file);
  }
  expect(heard).toEqual([]);
});
