import { expect, test, type Page } from "@playwright/test";
import { complaints as allComplaints, noBarrier, signIn } from "./help";
import { madeUpMarket } from "./market";

// The place Research, used as a person would. Every price, event, headline and holding is made up.
madeUpMarket(20);
// The graphics chip where there is one: the stand-in of a browser without it is ten times slower.
if (process.platform === "darwin") test.use({ launchOptions: { args: ["--use-angle=metal", "--enable-gpu"] } });

const SHOTS = process.env.FINBUZZ_SHOTS;
const main = (page: Page) => page.getByRole("main");
/** Nothing is being read or worked out any more, and the picture stands. */
const settled = async (page: Page) => {
  await expect(main(page).getByRole("heading", { level: 1 })).toBeVisible();
  await expect(main(page).getByRole("figure").or(main(page).getByRole("textbox")).or(main(page).getByRole("combobox")).first()).toBeVisible({ timeout: 20_000 });
  await expect(main(page).locator(".loading, [data-old], [class*='_waits_'][role=status]")).toHaveCount(0, { timeout: 20_000 });
};
/** What the browser complains about, with the address of each refusal. Without a graphics chip it also
 *  reports how slow its stand-in is, which says nothing about the page. */
const complaints = (page: Page) => {
  const heard = allComplaints(page);
  page.on("response", (r) => { if (r.status() >= 400) heard.push(`${r.status()} ${r.url()}`); });
  return { get all() { return heard.filter((s) => !s.includes("GPU stall due to ReadPixels")); } };
};
/** Whatever stands in the lower right corner, where the Core of the question rests. */
const underTheCore = (page: Page) => page.evaluate(() => {
  const corner = { left: innerWidth - 72, top: innerHeight - 92 };
  return [...document.querySelectorAll("main *")].flatMap((el) => {
    if (el.children.length || !el.textContent?.trim()) return [];
    const b = el.getBoundingClientRect();
    return b.width && b.right > corner.left && b.bottom > corner.top && b.top < innerHeight - 12 ? [el.textContent.trim()] : [];
  });
});
const PAGES = {
  market: "/app/research/market", sectors: "/app/research/sectors", news: "/app/research/news", find: "/app/research/find",
  share: "/app/research/share/ITC", choose: "/app/research/share", evidence: "/app/research/evidence", passage: "/app/research/evidence?look=research.find_in_filings",
};

test("health of the market: the figure is the server's, and the year behind is read by keys", async ({ page }) => {
  const heard = complaints(page);
  await signIn(page);
  const answers: number[] = [];
  page.on("response", async (r) => {
    if (!/\/api\/runs\/[\w-]+$/.test(r.url())) return;
    const run = await r.json().catch(() => null) as { ref?: string; result?: { payload?: { facts: { label: string; value: number }[] } } } | null;
    const fact = run?.ref === "market.breadth" && run.result?.payload?.facts.find((f) => f.label.includes("200-day"));
    if (fact) answers.push(fact.value);
  });
  await page.goto(PAGES.market);
  await settled(page);
  const figure = main(page).locator("header b").first();
  await expect.poll(() => answers.length).toBeGreaterThan(0);
  await expect(figure).toHaveText(new RegExp(`^${Math.round(answers[0]!)}`));
  const now = await main(page).getByRole("heading", { level: 2 }).first().innerText();
  await main(page).getByRole("slider").focus();
  for (let n = 0; n < 40; n++) await page.keyboard.press("ArrowLeft");
  await expect(main(page).getByRole("heading", { level: 2 }).first()).not.toHaveText(now);
  await expect(main(page).getByRole("heading", { level: 2 }).first()).toContainText(/^On \d/);
  await main(page).getByRole("link", { name: "See which sectors lead" }).click();
  await expect(page).toHaveURL(PAGES.sectors);
  expect(heard.all).toEqual([]);
});

test("one share: what one holds of it, one's own trades on it, and its price goes along to the size", async ({ page }) => {
  const heard = complaints(page), asked: string[] = [];
  page.on("request", (r) => asked.push(r.url()));
  await signIn(page);
  await page.goto(PAGES.share);
  await settled(page);
  await expect(main(page).getByRole("link", { name: /^You own ₹/ })).toBeVisible({ timeout: 20_000 });
  const price = (await main(page).locator("header b").first().innerText()).replace(/[₹,]/g, "");
  await main(page).getByRole("button", { name: "More", exact: true }).click();
  await main(page).getByRole("button", { name: "My trades on its chart" }).click();
  await expect(main(page).getByRole("group", { name: "Your trades" }).getByRole("table")).toContainText("breakout", { timeout: 20_000 });
  await expect(main(page).getByRole("group", { name: "Why" })).toContainText("Base of four months (made up)");
  await main(page).getByRole("link", { name: "Work out how many to buy" }).click();
  await expect(page).toHaveURL(/\/app\/portfolio\/size(\?result=[\w-]+)?$/);
  await expect(main(page).getByLabel("Price at which you buy")).toHaveValue(new RegExp(`^${Number(price).toFixed(0).slice(0, 2)}`));
  const [entry, stop] = await Promise.all(["Price at which you buy", "Price at which you give up"].map((l) => main(page).getByLabel(l).inputValue()));
  expect(Number(entry!.replaceAll(",", ""))).toBeCloseTo(Number(price), 1);
  expect(Number(stop!.replaceAll(",", ""))).toBeLessThan(Number(price));
  // What a person holds or plans never stands in an address.
  expect(asked.filter((url) => /quantity|entry=|stop=|Made(%20|\+)up/i.test(url))).toEqual([]);
  expect(heard.all).toEqual([]);
});

test("find shares: a rule is taken away and the list is sifted again, and no model is asked without a press", async ({ page }) => {
  const heard = complaints(page);
  await signIn(page);
  await page.goto(PAGES.find);
  await settled(page);
  await expect(main(page).getByRole("heading", { level: 2 }).first()).toContainText(/pass/i);
  const stopped = main(page).getByText("stopped"), before = await stopped.count();
  await main(page).getByRole("button", { name: /^Take away: / }).first().click();
  await expect(stopped).toHaveCount(0);
  await main(page).getByRole("button", { name: "Find shares" }).click();
  await expect(stopped).toHaveCount(before - 1);
  await main(page).getByRole("link", { name: "In my own words" }).click();
  // A model takes part in this one, so nothing starts before the press.
  await expect(main(page).getByRole("button", { name: "Read my words" })).toBeVisible();
  await expect(main(page).locator("[data-silver]")).toHaveCount(0);
  expect(heard.all).toEqual([]);
});

test("news: a story is chosen by keys, says its day and leads to its paper", async ({ page }) => {
  const heard = complaints(page);
  await signIn(page);
  await page.goto(PAGES.news);
  await settled(page);
  await expect(main(page).getByRole("button", { name: /ITC opens a made-up factory/ })).toBeVisible();
  const story = main(page).getByRole("button", { name: /INFY wins a contract/ });
  await story.focus();
  await page.keyboard.press("Enter");
  await expect(story).toHaveAttribute("aria-pressed", "true");
  await expect(main(page)).toContainText("INFY wins a contract that does not exist (made up)");
  expect(heard.all).toEqual([]);
});

test("a company is chosen by its name, and an address that is no share says so", async ({ page }) => {
  await signIn(page);
  await page.goto(PAGES.choose);
  await expect(main(page).getByRole("list", { name: "The shares you own" }).getByRole("link")).toHaveCount(8);
  await page.goto("/app/research/share/%3Cb%3E");
  await expect(main(page)).toContainText("is no symbol of a share");
});

test("a person with nothing saved sees every page of Research at work, and nothing looks broken", async ({ page }) => {
  test.setTimeout(90_000);
  const heard = complaints(page);
  await signIn(page, "ravi@example.com");
  for (const [name, at] of Object.entries(PAGES)) {
    await test.step(name, async () => {
      await page.goto(at);
      await settled(page);
      await page.waitForTimeout(700);
      if (SHOTS) await page.screenshot({ path: `${SHOTS}/none-${name}.png` });
      expect.soft(await main(page).getByRole("alert").allInnerTexts(), name).toEqual([]);
      await expect.soft(main(page), name).not.toContainText(/could not be read|not known|You own/);
    });
  }
  expect(heard.all).toEqual([]);
  // The Indian Infosys in rupees must not stand on the page of the one in New York.
  await page.goto("/app/research/share/INFY?market=US");
  await settled(page);
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/none-us.png` });
  await expect(main(page)).not.toContainText("₹");
});

for (const [width, height] of [[1440, 900], [1280, 720]] as const) {
  test(`the whole picture stands on the first screen at ${width} by ${height}, and nothing lies under the Core`, async ({ page }) => {
    test.setTimeout(90_000);
    await page.setViewportSize({ width, height });
    await signIn(page);
    for (const [name, at] of Object.entries(PAGES)) {
      if (["choose", "passage", "evidence"].includes(name)) continue;
      await test.step(name, async () => {
        await page.goto(at);
        await settled(page);
        await page.waitForTimeout(900);
        if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}-${width}.png` });
        const ends = await main(page).getByRole("figure").first().evaluate((f) => f.getBoundingClientRect().bottom);
        expect.soft(ends, name).toBeLessThanOrEqual(height);
        expect.soft(await underTheCore(page), name).toEqual([]);
      });
    }
  });
}

for (const [width, height, motion] of [[1440, 900, "no-preference"], [768, 1024, "reduce"], [360, 780, "no-preference"]] as const) {
  test(`no barrier on any page of Research at ${width}, motion ${motion}`, async ({ page }) => {
    test.setTimeout(90_000);
    const heard = complaints(page);
    await page.emulateMedia({ reducedMotion: motion });
    await page.setViewportSize({ width, height });
    await signIn(page);
    for (const [name, at] of Object.entries(PAGES)) {
      await test.step(name, async () => {
        await page.goto(at);
        await settled(page);
        await page.waitForTimeout(700);
        await noBarrier(page);
        expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), name).toBeLessThanOrEqual(0);
        const small = await main(page).evaluate((m) => [...m.querySelectorAll<HTMLElement>("*")].filter((e) => !e.children.length && e.textContent?.trim() && e.getClientRects().length && parseFloat(getComputedStyle(e).fontSize) < 15).map((e) => e.textContent));
        expect(small, `${name}: words under 15 pixels`).toEqual([]);
      });
    }
    expect(heard.all).toEqual([]);
  });
}
