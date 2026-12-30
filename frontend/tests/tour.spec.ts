import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";
import { complaints, noBarrier, signIn } from "./help";

// The Finbuzz of these journeys keeps no market prices, so the figures of the land are made up here
// and the page says so. That they are the right ones for real prices is proved in test_tour.py.
const SECTORS = ["Pharma", "Bank", "PSU Bank", "IT", "Realty", "FMCG", "Auto", "Infrastructure", "Energy", "Metal", "Media"];
const WEEKS = 26;
const weeks = Array.from({ length: WEEKS }, (_, n) => new Date(Date.UTC(2026, 11, 24) - (WEEKS - 1 - n) * 7 * 86_400_000).toISOString().slice(0, 10));
const ahead = (i: number, j: number) => Number((8 - 2.4 * i + 9 * Math.sin(i * 1.7 + j / 4) * Math.cos(j / 7)).toFixed(2));
const RELIEF = {
  status: "ok", reason: "", run: "made-up", day: weeks.at(-1), retrieved_at: "2026-12-26T04:27:00+05:30", sources: ["made up"], made_up: true, left_out: [], weeks,
  sectors: SECTORS.map((name, i) => ({ symbol: `NIFTY${name.replace(" ", "").toUpperCase()}`, name: `Nifty ${name}`, ahead: weeks.map((_, j) => ahead(i, j)) })),
};
const signed = (v: number) => `${v < 0 ? "−" : "+"}${Math.abs(v).toLocaleString("en-IN", { maximumFractionDigits: 2 })}%`;
const ROTATION = (JSON.parse(readFileSync(new URL("../src/tour/examples/sectors.json", import.meta.url), "utf8")) as { result: object }).result;

/** Without a graphics chip the browser of the test reports how slow its stand-in is. */
const ours = (heard: string[]) => heard.filter((s) => !s.includes("GPU stall due to ReadPixels"));
// The graphics chip where there is one: the stand-in of a browser without it is ten times slower.
if (process.platform === "darwin") test.use({ launchOptions: { args: ["--use-angle=metal", "--enable-gpu"] } });
const main = (page: Page) => page.getByRole("main");
const land = (page: Page) => main(page).getByRole("slider", { name: "Sectors against the Nifty 50, by week" });

/** The land's figures, and a count of what the graphics chip is asked to draw. */
async function withLand(page: Page): Promise<void> {
  await page.route("**/api/tour/relief", (r) => r.fulfill({ json: RELIEF }));
  await page.route("**/api/runs/made-up", (r) => r.fulfill({ json: { id: "made-up", kind: "service", ref: "sectors.rotation", title: "Sectors", status: "done", state: "Done", reason: "", reason_code: "", progress: "", steps: [], input: { given: {} }, created_at: "2026-12-26T00:00:00Z", finished_at: "2026-12-26T00:00:00Z", result: ROTATION } }));
  await page.addInitScript(() => {
    const seen = { calls: 0, triangles: 0, most: 0, ratio: 0 };
    Object.assign(window, { drawn: seen });
    const real = WebGL2RenderingContext.prototype.drawElements;
    const clear = WebGL2RenderingContext.prototype.clear;
    WebGL2RenderingContext.prototype.clear = function (mask) { seen.triangles = 0; return clear.call(this, mask); };
    WebGL2RenderingContext.prototype.drawElements = function (mode, count, type, offset) {
      seen.calls++; seen.triangles += count / 3; seen.most = Math.max(seen.most, seen.triangles);
      const canvas = this.canvas as HTMLCanvasElement;
      seen.ratio = canvas.width / canvas.clientWidth;
      return real.call(this, mode, count, type, offset);
    };
  });
}
const drawn = (page: Page) => page.evaluate(() => (window as unknown as { drawn: { calls: number; most: number; ratio: number } }).drawn);
const still = (page: Page) => expect(land(page).locator("[data-still=yes]")).toHaveCount(1, { timeout: 15_000 });
const lefts = (page: Page) => land(page).locator("svg text").evaluateAll((all) => all.map((t) => Math.round(t.getBoundingClientRect().left)).join());

test("from a wish in one's own words to the form that does it, by keys only", async ({ page }) => {
  const heard = complaints(page);
  await withLand(page);
  await signIn(page);
  await page.goto("/app/tour");
  await page.getByRole("searchbox", { name: "What do you want to do?" }).focus();
  await page.keyboard.type("can I afford this trade");
  await expect(main(page).getByRole("link", { name: "Position size" })).toBeVisible();
  // The words go into the address a moment after the last letter. Keys pressed by a test are faster.
  await expect(page).toHaveURL(/want=can\+I\+afford\+this\+trade/);
  for (let n = 0; n < 12; n++) {
    await page.keyboard.press("Tab");
    if (await page.evaluate(() => document.activeElement?.getAttribute("href") === "/app/c/risk.position_size")) break;
  }
  await page.keyboard.press("Enter");
  // A feature works it out, so its page opens.
  await expect(page).toHaveURL(/\/app\/portfolio\/size/);
  await page.goBack();
  // The words are still there, because the address holds them.
  await expect(page.getByRole("searchbox", { name: "What do you want to do?" })).toHaveValue("can I afford this trade");
  expect(ours(heard)).toEqual([]);
});

test("every page stands in a list too, by its question, and opens from there", async ({ page }) => {
  await withLand(page);
  await signIn(page);
  await page.goto("/app/tour");
  await main(page).getByRole("button", { name: "Every page as a list" }).click();
  await expect(main(page).getByRole("link", { name: /^Health of the market/ })).toContainText("Is the whole market rising");
  await main(page).getByRole("link", { name: /^Size and true cost/ }).click();
  await expect(page).toHaveURL(/\/app\/portfolio\/size/);
});

// The land of the sectors: since the new look neither Today nor the guide shows it (Sectors has its own
// picture, tests/research.spec.ts). Its code is still there, so its journeys wait here and do not run.
test.describe("the land of before", () => {
test.skip(true, "no page shows it since the new look");

test("the land is read, turned and opened by keys, and every height is the figure of the table", async ({ page }) => {
  const heard = complaints(page);
  await withLand(page);
  await signIn(page);
  await page.goto("/app");
  await land(page).scrollIntoViewIfNeeded();
  await still(page);
  await land(page).focus();
  const best = SECTORS.map((_, i) => ahead(i, WEEKS - 1)), first = best.indexOf(Math.max(...best));
  await page.keyboard.press("ArrowUp");
  await expect(land(page)).toHaveAttribute("aria-valuetext", new RegExp(`^Nifty ${SECTORS[first]}, week to 17 Dec 2026: ${signed(ahead(first, WEEKS - 2)).replace(/[+.]/g, "\\$&")} against`));
  const before = await lefts(page);
  await page.keyboard.press("Shift+ArrowLeft");
  await still(page);
  expect(await lefts(page)).not.toBe(before);
  await page.keyboard.press("t");
  const table = main(page).getByRole("table", { name: "Sectors against the Nifty 50" });
  await expect(table.getByRole("row")).toHaveCount(WEEKS + 1);
  await expect(table.getByRole("row").nth(1).getByRole("cell").nth(first)).toHaveText(signed(best[first]!));
  await land(page).focus();
  await page.keyboard.press("End");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/app\/tour\?sector=NIFTY/);
  // A new page: the keyboard goes to its sheet, and its name is that of the sector.
  await expect(main(page)).toBeFocused();
  await expect(main(page).getByRole("heading", { level: 1 })).toHaveText(/^Nifty /);
  await expect(main(page).getByRole("region", { name: /^Nifty / })).toBeVisible();
  expect(ours(heard)).toEqual([]);
});

test("the land costs little: few triangles, no frame while it stands still or out of sight", async ({ page }) => {
  await withLand(page);
  await signIn(page);
  await page.goto("/app/harness/files");
  await expect(main(page).getByRole("heading", { level: 1 })).toBeVisible();
  // A page without a land does not even fetch what draws it.
  expect(await page.evaluate(() => performance.getEntriesByType("resource").filter((r) => r.name.includes("/scene-") || r.name.includes("/stage-")).length)).toBe(0);
  await page.goto("/app");
  await still(page);
  const one = await drawn(page);
  expect(one.calls).toBeGreaterThan(0);
  expect(one.most).toBeLessThan(20_000);
  expect(one.ratio).toBeLessThanOrEqual(2.01);
  await page.waitForTimeout(600);
  expect((await drawn(page)).calls).toBe(one.calls);
  await page.evaluate(() => scrollTo(0, document.body.scrollHeight));
  await page.waitForTimeout(200);
  await main(page).getByRole("button", { name: "Turn left" }).evaluate((b: HTMLButtonElement) => b.click());
  await page.waitForTimeout(400);
  expect((await drawn(page)).calls).toBe(one.calls);
  // Back in sight it goes on from where it was asked to be.
  await land(page).evaluate((e) => e.scrollIntoView());
  await expect.poll(async () => (await drawn(page)).calls).toBeGreaterThan(one.calls);
});

test("under reduced motion it is a flat map that nothing has to load", async ({ page }) => {
  const heard = complaints(page), asked: string[] = [];
  page.on("request", (r) => asked.push(r.url()));
  await page.emulateMedia({ reducedMotion: "reduce" });
  await withLand(page);
  await signIn(page);
  await page.goto("/app");
  await land(page).scrollIntoViewIfNeeded();
  await expect(land(page).locator("svg .contour").first()).toBeAttached();
  await expect(main(page).getByRole("button", { name: "Turn left" })).toHaveCount(0);
  const map = (await land(page).locator("svg").boundingBox())!;
  await page.mouse.move(map.x + map.width * 0.5, map.y + map.height * 0.4);
  await expect(land(page)).toHaveAttribute("aria-valuetext", /week to/);
  expect(asked.filter((url) => url.includes("/scene-"))).toEqual([]);
  expect(ours(heard)).toEqual([]);
});

test.describe("on a phone", () => {
  test.use({ hasTouch: true, viewport: { width: 360, height: 780 } });
  test("a finger sideways turns the land, and up or down scrolls the page", async ({ page }) => {
    await withLand(page);
    await signIn(page);
    await page.goto("/app");
    await land(page).evaluate((e) => e.scrollIntoView({ block: "center" }));
    await still(page);
    const wire = await page.context().newCDPSession(page);
    const box = (await land(page).locator("canvas").boundingBox())!, x = box.x + box.width / 2, y = box.y + box.height / 2;
    const swipe = async (dx: number, dy: number) => {
      await wire.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x, y }] });
      for (let n = 1; n <= 8; n++) await wire.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x: x + (dx * n) / 8, y: y + (dy * n) / 8 }] });
      await wire.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
      await page.waitForTimeout(700);
    };
    const [names, top] = [await lefts(page), await page.evaluate(() => scrollY)];
    await swipe(120, 0);
    await still(page);
    expect(await lefts(page)).not.toBe(names);
    expect(await page.evaluate(() => scrollY)).toBe(top);
    const turned = await lefts(page);
    await swipe(0, -160);
    expect(await page.evaluate(() => scrollY)).toBeGreaterThan(top + 60);
    await still(page);
    expect(await lefts(page)).toBe(turned);
  });
});

test("the land stands at the top of the day, and its sector opens in the guide", async ({ page }) => {
  await withLand(page);
  await signIn(page);
  await page.goto("/app");
  await expect(main(page).getByRole("heading", { level: 2 }).first()).toHaveText("Sectors against the Nifty 50");
  await still(page);
  await main(page).getByRole("button", { name: /^Open Nifty/ }).click();
  await expect(page).toHaveURL(/\/app\/tour\?sector=NIFTY/);
  await expect(main(page).getByRole("region", { name: /^Nifty / })).toBeInViewport();
});

for (const [width, height] of [[1440, 900], [768, 1024], [360, 780]] as const) {
  test(`every word on the land is whole and none covers another at ${width}, from all sides`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await withLand(page);
    await signIn(page);
    await page.goto("/app");
    await still(page);
    await page.evaluate(() => document.fonts.ready);
    for (const press of ["", "Turn right", "Turn right", "Turn right", "From above"]) {
      if (press) await main(page).getByRole("button", { name: press }).click();
      await still(page);
      const words = await land(page).locator("svg text:not([display])").evaluateAll((all) => all.map((t) => { const b = t.getBoundingClientRect(), s = t.closest("svg")!.getBoundingClientRect(); return { says: t.textContent, pin: t.classList.contains("pin"), left: b.left - s.left, right: s.right - b.right, x: b.left, x2: b.right, y: b.top + 2, y2: b.bottom - 2 }; }));
      expect(words.length, press).toBeGreaterThan(6);
      for (const w of words) expect(Math.min(w.left, w.right), `${press}: ${w.says}`).toBeGreaterThan(-3);
      const met = words.flatMap((a, n) => words.slice(n + 1).filter((b) => !(a.pin && b.pin) && a.x < b.x2 && b.x < a.x2 && a.y < b.y2 && b.y < a.y2).map((b) => `${a.says} on ${b.says}`));
      expect(met, press).toEqual([]);
    }
    // The level that every height is measured from always has its name.
    await main(page).getByRole("button", { name: "From the side" }).click();
    await still(page);
    await expect(land(page).locator("svg .level.zero:not([display])")).toHaveText("Nifty 50");
  });
}

test("before the sectors were worked out nothing is drawn, and it offers to do it", async ({ page }) => {
  const heard = complaints(page);
  await signIn(page);
  await page.goto("/app");
  await expect(main(page).getByRole("button", { name: "Work out the sectors" })).toBeVisible();
  await expect(main(page).locator("canvas")).toHaveCount(0);
  await noBarrier(page);
  expect(ours(heard)).toEqual([]);
});

});

test("the guide is one map: the route is lit as one walks, a place opens its page, and it stays lit", async ({ page }) => {
  const heard = complaints(page);
  await signIn(page);
  await page.goto("/app/tour");
  const map = main(page).getByRole("slider", { name: "The route through Finbuzz" });
  await expect(map.locator("[data-still=yes]")).toHaveCount(1, { timeout: 15_000 });
  await expect(map.locator("circle.stop.lit:not([display])")).toHaveCount(0);
  await main(page).getByRole("button", { name: "Before a trade" }).click();
  await expect(map).toHaveAttribute("aria-valuetext", /^Before a trade: Find shares/);
  await expect(map.locator("circle.stop.lit:not([display])")).toHaveCount(4);
  // No name lies on another.
  await expect(map.locator("[data-still=yes]")).toHaveCount(1);
  const words = await map.locator("svg text:not([display])").evaluateAll((all) => all.map((t) => { const b = t.getBoundingClientRect(); return { says: t.textContent, x: b.left, x2: b.right, y: b.top + 3, y2: b.bottom - 3 }; }));
  expect(words.length).toBeGreaterThan(12);
  expect(words.flatMap((a, n) => words.slice(n + 1).filter((b) => a.x < b.x2 && b.x < a.x2 && a.y < b.y2 && b.y < a.y2).map((b) => `${a.says} on ${b.says}`))).toEqual([]);
  await main(page).getByRole("button", { name: "Open Find shares" }).click();
  await expect(page).toHaveURL(/\/app\/research\/find/);
  await page.goBack();
  await expect(map.locator("circle.stop.been")).toHaveCount(1);
  expect(ours(heard)).toEqual([]);
});

for (const [width, height, look] of [[1440, 900, "light"], [768, 1024, "dark"], [360, 780, "light"], [360, 780, "dark"]] as const) {
  test(`no barrier in the guide at ${width} in ${look}`, async ({ page }) => {
    test.setTimeout(120_000);
    const heard = complaints(page);
    await page.emulateMedia({ colorScheme: look });
    await page.setViewportSize({ width, height });
    await withLand(page);
    await signIn(page);
    // The page of one feature is the feature's own page now; portfolio-lab.spec.ts and research.spec.ts hold them.
    for (const at of ["", "?want=tax"]) {
      await test.step(at || "guide", async () => {
        await page.goto(`/app/tour${at}`);
        await expect(main(page).getByRole("heading", { level: 1 })).toBeVisible();
        await expect(main(page).locator(".loading")).toHaveCount(0, { timeout: 15_000 });
        // Words that still come into focus are pale for a moment.
        await page.waitForTimeout(900);
        await noBarrier(page);
        expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), at).toBeLessThanOrEqual(0);
      });
    }
    expect(ours(heard)).toEqual([]);
  });
}
