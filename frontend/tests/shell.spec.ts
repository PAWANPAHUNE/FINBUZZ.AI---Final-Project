import { expect, test } from "@playwright/test";
import { complaints, noBarrier, signIn } from "./help";

const SHOTS = process.env.FINBUZZ_SHOTS;

test("without a sign-in the app leads to the sign-in page", async ({ page }) => {
  await page.goto("/app/harness/services");
  await expect(page).toHaveURL(/\/sign-in$/);
});

test("the frame: six places, their pages and the search, with nothing refused by the content policy", async ({ page }) => {
  const heard = complaints(page);
  await signIn(page);
  await page.goto("/app");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  const menu = page.getByRole("navigation", { name: "Places", exact: true });
  for (const name of ["Agents", "Research", "Portfolio", "Lab", "Harness", "Today"]) {
    await menu.getByRole("link", { name, exact: true }).click();
    await expect(menu.getByRole("link", { name, exact: true })).toHaveAttribute("aria-current", "page");
    await expect(page.getByRole("main").getByRole("heading", { level: 1 })).toBeVisible();
  }
  // Every service is found by the search, with the keyboard alone.
  await page.keyboard.press("ControlOrMeta+k");
  await page.keyboard.type("position si");
  await expect(page.getByRole("option", { name: /Position size/ })).toBeVisible();
  await noBarrier(page);
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/app\/portfolio\/size/);
  await expect(page.getByRole("heading", { level: 1 })).toContainText("How many shares fit");
  await page.goBack();
  // Today keeps the result it shows in its address.
  await expect(page).toHaveURL(/\/app\/?(\?result=[0-9a-f-]+)?$/);
  expect(heard).toEqual([]);
});

/** Each page of the shell with the question that is its title. */
const PAGES: [string, string | RegExp][] = [
  ["/app/first", /begin|show you round/], ["/app/agents/earlier", "What did my agents do?"], ["/app/approvals", "What waits for my yes?"],
  ["/app/harness", "What may my agents do?"], ["/app/harness/memory", "What does Finbuzz remember about me?"], ["/app/harness/services", "What can my agents use?"], ["/app/harness/files", "What may my agents read?"],
  ["/app/harness/models", "Who does the thinking?"], ["/app/harness/runs", "What has run so far?"], ["/app/harness/improvement", "Do my agents get better?"],
  ["/app/settings", "How is Finbuzz set up?"], ["/app/settings/stop", "Should all orders stop?"], ["/app/settings/schedules", "What runs by itself?"],
  ["/app/settings/sources", "Where do the figures come from?"], ["/app/settings/health", "Does everything run?"], ["/app/settings/vault", "Where are my keys?"],
];

for (const [width, height] of [[1440, 900], [390, 844]] as const) {
  test(`no page of the shell has a barrier or runs over at ${width}`, async ({ page }) => {
    test.setTimeout(150_000);
    // Without movement: a word that is still coming into focus has no contrast yet.
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.setViewportSize({ width, height });
    await signIn(page);
    for (const [path, question] of PAGES) {
      await test.step(path, async () => {
        await page.goto(path);
        await expect(page.getByRole("heading", { level: 1 })).toContainText(question);
        await page.waitForLoadState("networkidle");
        await noBarrier(page);
        expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
        if (SHOTS) await page.screenshot({ path: `${SHOTS}/${path.slice(5).replaceAll("/", "-")}-${width}.png` });
      });
    }
  });
}

test("on a phone everything else stands behind one button", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await signIn(page);
  await page.goto("/app/harness/runs");
  await page.getByRole("button", { name: /More/ }).click();
  await expect(page.getByRole("link", { name: "Stop switch" }).last()).toBeVisible();
  await noBarrier(page);
  await page.getByRole("link", { name: "Goals", exact: true }).click();
  await expect(page).toHaveURL(/\/app\/portfolio\/goals(\?result=[0-9a-f-]+)?$/);
  await expect(page.locator("#everything")).toHaveCount(0);
});

test("the steps of a run arrive on the page without loading it again", async ({ page }) => {
  await signIn(page);
  await page.goto("/app");
  const id = await page.evaluate(async () => {
    const reply = await fetch("/api/runs", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question: "count slowly", plain: true }),
    });
    return ((await reply.json()) as { id: string }).id;
  });
  let loads = 0;
  page.on("load", () => loads++);
  await page.goto(`/app/runs/${id}`);
  // The stage of the work says more with each step, until the answer stands under the picture.
  const work = page.getByRole("button", { name: /^Work/ }), seen = new Set<string>();
  await expect.poll(async () => { seen.add((await work.textContent()) ?? ""); return page.getByRole("button", { name: "Stop", exact: true }).count(); }, { intervals: [50], timeout: 20_000 }).toBe(0);
  expect(seen.size).toBeGreaterThan(1);
  await expect(page.getByRole("status").filter({ hasText: /The answer is ready|There is no answer/ })).toBeAttached();
  expect(loads).toBe(1);
});

test("nobody opens the run of another", async ({ page, browser }) => {
  await signIn(page);
  await page.goto("/app");
  const id = await page.evaluate(async () => {
    const reply = await fetch("/api/runs", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question: "mine alone", plain: true }),
    });
    return ((await reply.json()) as { id: string }).id;
  });
  const other = await (await browser.newContext()).newPage();
  await signIn(other, "ravi@example.com");
  await other.goto(`/app/runs/${id}`);
  await expect(other.getByRole("alert")).toContainText("no such run");
});

test("the answer of a service stands on the page when its run ends", async ({ page }) => {
  await signIn(page);
  await page.goto("/app");
  const id = await page.evaluate(async () => {
    const { example } = await (await fetch("/api/capabilities/sums.sip")).json();
    const reply = await fetch("/api/capabilities/sums.sip/runs", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ given: example }),
    });
    return ((await reply.json()) as { id: string }).id;
  });
  await page.goto(`/app/runs/${id}`);
  await expect(page.getByRole("main").getByRole("term").first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Stop", exact: true })).toHaveCount(0);
});
