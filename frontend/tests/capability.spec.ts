import { expect, test, type Locator, type Page } from "@playwright/test";
import { complaints, noBarrier, signIn } from "./help";

const SHOTS = process.env.FINBUZZ_SHOTS;
/** What the browser itself notes when a server says no. The page has to say it in words, which is tested. */
const REFUSED = /Failed to load resource/;

const wide = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
const answer = (page: Page) => page.getByRole("region", { name: "Result" });

/** Goes on with Tab alone until the thing has the focus. */
async function tabTo(page: Page, thing: Locator, most = 80): Promise<void> {
  for (let n = 0; n < most; n++) {
    await page.keyboard.press("Tab");
    if (await thing.evaluate((e) => e === document.activeElement).catch(() => false)) return;
  }
  throw new Error(`not reached with ${most} presses of Tab`);
}

async function paste(page: Page, text: string): Promise<void> {
  await page.evaluate((t) => navigator.clipboard.writeText(t), text);
  await page.keyboard.press("ControlOrMeta+v");
}

/** Everything that the sentence does not say stands behind "More" of the page (a phone has a "More" in
 *  its menu too). An example may still come in while one presses, and takes the part along behind "More":
 *  then it is pressed again. A form without boxes has no "Set more". */
async function setMore(page: Page): Promise<Locator> {
  const main = page.getByRole("main"), more = main.getByRole("button", { name: "More", exact: true });
  const all = main.getByRole("button", { name: "Set more" }), what = main.getByRole("button", { name: "What it does" });
  const boxes = main.getByRole("form", { name: /, every box$/ });
  await expect(more.or(what).first()).toBeVisible();
  await expect(async () => {
    if (!(await what.isVisible())) await more.click({ timeout: 1_000 });
    await expect(what).toBeVisible({ timeout: 1_000 });
    if (!(await all.count())) return;
    if (!(await boxes.isVisible())) await all.click({ timeout: 1_000 });
    await expect(boxes).toBeVisible({ timeout: 1_000 });
  }).toPass({ timeout: 20_000 });
  return boxes;
}

for (const [width, height] of [[1440, 900], [1280, 720], [360, 780]] as const) {
  test(`a service is found, tried and read with the keyboard alone at ${width}`, async ({ page }) => {
    const heard = complaints(page);
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.setViewportSize({ width, height });
    await signIn(page);
    await page.goto("/app/harness/services");
    const seen = async (name: string) => {
      await noBarrier(page);
      expect(await wide(page)).toBeLessThanOrEqual(0);
      if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}-${width}.png`, fullPage: true });
    };
    await tabTo(page, page.getByRole("searchbox", { name: "Find a service" }));
    await page.keyboard.type("futures size");
    await tabTo(page, page.getByRole("link", { name: /^Futures size/ }));
    await page.keyboard.press("Enter");
    // The list asks for every form to mark the slow ones, so on a busy machine the next page is not at once.
    await expect(page.getByRole("heading", { level: 1, name: "Futures size" })).toBeVisible({ timeout: 20_000 });
    // Nobody finds an empty page. The first visit works the example out and says that it is one; a later
    // one shows what the person last asked.
    await expect(answer(page).getByRole("heading", { level: 2 }).first()).toBeVisible({ timeout: 20_000 });
    if (width === 1440) {
      await expect(page.getByRole("form").getByText("An example")).toBeVisible();
      await expect(page).toHaveURL(/^[^?]*\/app\/c\/risk\.futures_size\?result=[0-9a-f-]{36}$/);
    }
    await seen("example");
    if (width > 700) expect(await answer(page).locator("[data-fits]").evaluate((e) => e.getBoundingClientRect().bottom)).toBeLessThanOrEqual(height + 1);
    const first = page.url();
    await tabTo(page, page.getByRole("textbox", { name: "Account" }));
    await page.keyboard.press("ControlOrMeta+a");
    await page.keyboard.type("5000000");
    await page.keyboard.press("Enter");
    await expect(page).not.toHaveURL(first);
    await expect(page.getByRole("status").filter({ hasText: "The answer is here." })).toBeAttached({ timeout: 20_000 });
    await seen("answer");
    expect(heard).toEqual([]);

    // The address alone brings the answer and what was typed back.
    await page.reload();
    await expect(page.getByRole("textbox", { name: "Account" })).toHaveValue("50,00,000");
    await expect(answer(page).getByRole("heading", { level: 2 }).first()).toBeVisible();
  });
}

test("a service that a feature works out opens on the page of that feature", async ({ page }) => {
  await signIn(page);
  await page.goto("/app/c/risk.true_cost");
  await expect(page).toHaveURL(/\/app\/portfolio\/size\?look=risk\.true_cost/);
  await expect(page.getByRole("link", { name: "What it costs" })).toHaveAttribute("aria-current", "page");
});

test("ten holdings are pasted from a sheet, and the wrong one is marked in its cell", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await signIn(page);
  await page.goto("/app/c/risk.exposure");
  // The example is worked out first; its answer would move the boxes while one pastes into them.
  await expect(page.getByRole("status").filter({ hasText: "The answer is here." })).toBeAttached({ timeout: 20_000 });
  const form = await setMore(page), grid = form.getByRole("table", { name: "Holdings" });
  await grid.getByRole("textbox", { name: "Symbol, row 1", exact: true }).focus();
  const names = ["INFY", "TCS", "ITC", "LT", "SBIN", "WIPRO", "HDFC BANK", "RELIANCE", "TITAN", "NTPC"];
  await paste(page, ["Symbol\tQuantity\tAverage cost\tPrice\tSector", ...names.map((n, k) => `${n}\t${k + 1}0\t1,400\t1,500.50\tMade up`)].join("\n"));
  await expect(grid.getByRole("textbox", { name: "Symbol, row 10", exact: true })).toHaveValue("NTPC");
  await expect(grid.getByRole("textbox", { name: "Price, row 10", exact: true })).toHaveValue("1,500.50");
  await form.getByRole("button", { name: "Work it out" }).click();
  await expect(page.getByRole("alert").first()).toBeVisible();
  const wrong = grid.locator("[aria-invalid=true]");
  await expect(wrong).toHaveCount(1);
  await expect(wrong).toHaveAccessibleName("Symbol, row 7");
  await expect(wrong).toHaveAccessibleDescription(/without spaces/);
  await noBarrier(page);
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/faults.png`, fullPage: true });
  await wrong.fill("HDFCBANK");
  await form.getByRole("button", { name: "Work it out" }).click();
  await expect(answer(page).getByText("HDFCBANK").first()).toBeVisible({ timeout: 20_000 });
  expect(page.url()).not.toMatch(/HDFC|1500|1400/);
});

test("a service that changes records shows every value and waits for a yes", async ({ page }) => {
  await signIn(page);
  let sent = 0;
  page.on("request", (r) => { if (r.method() === "POST" && r.url().includes("/api/forms/")) sent++; });
  await page.goto("/app/c/risk.set_rule");
  await page.getByRole("textbox", { name: "Rule ID" }).fill("made-up-rule");
  await page.getByRole("textbox", { name: "Text" }).fill("I never do a made-up thing");
  await page.getByRole("button", { name: "Look over what changes" }).click();
  const panel = page.getByRole("region", { name: "Add or change a trading rule" });
  await expect(panel).toContainText("I never do a made-up thing");
  await noBarrier(page);
  expect(sent).toBe(0);
  await panel.getByRole("button", { name: "Yes, do exactly this" }).click();
  // The server asks whose values they are when some of the example are left.
  const mine = page.getByLabel("I looked at every value. They are mine.");
  await expect(mine.or(answer(page)).first()).toBeVisible({ timeout: 20_000 });
  if (await mine.isVisible()) {
    await mine.check();
    await page.getByRole("button", { name: "Look over what changes" }).click();
    await panel.getByRole("button", { name: "Yes, do exactly this" }).click();
  }
  await expect(answer(page)).toContainText("Your rule is saved.", { timeout: 20_000 });
  await expect(answer(page)).toContainText("I never do a made-up thing");
});

test("a run without an answer says why, and gives no figure", async ({ page }) => {
  await signIn(page);
  // Nobody has saved a day for these shares, so the example ends without an answer too.
  await page.goto("/app/c/risk.events");
  await expect(page.getByRole("alert").first()).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText("Change a word above and try again.")).toBeVisible();
  await expect(answer(page).getByRole("table")).toHaveCount(0);
  await noBarrier(page);
});

test("a switched-off service says why, in the list and on its own page", async ({ page }) => {
  // No service of the registry is switched off today, so one reply of the server is changed on its way.
  const why = "The licence of its data does not allow this yet";
  await signIn(page);
  await page.route("**/api/forms/risk.exposure*", async (route) => {
    const reply = await route.fetch();
    await route.fulfill({ response: reply, json: { ...(await reply.json()) as object, off: why } });
  });
  await page.goto("/app/harness/services?q=exposure");
  const line = page.getByRole("link", { name: /^Exposure and concentration/ });
  // The list says that it is off; why stands on its own page.
  await expect(line).toContainText("Switched off");
  await noBarrier(page);
  await line.click();
  await expect(page.getByText("Built, but switched off.")).toBeVisible();
  await expect(page.getByRole("main")).toContainText(why);
  await expect(page.getByRole("button", { name: "Work it out" })).toHaveCount(0);
  await noBarrier(page);
});

test("every service of the registry draws its form, with every kind of box known", async ({ page }) => {
  test.setTimeout(240_000);
  // This is about boxes: 266 pages that each come in with a movement take twice as long.
  await page.emulateMedia({ reducedMotion: "reduce" });
  const heard = complaints(page);
  await signIn(page);
  await page.goto("/app/harness/services");
  const reply = await page.evaluate(async () => (await (await fetch("/api/services")).json()) as { services: { capabilities: { id: string; title: string }[] }[] });
  const all = reply.services.flatMap((s) => s.capabilities);
  expect(all.length).toBeGreaterThan(100);
  const wrong: string[] = [];
  const own: string[] = [];
  for (const { id, title } of all) {
    // The address changes inside the page, as a link does it; each form is still drawn anew.
    await page.evaluate((to) => { history.pushState({}, "", to); dispatchEvent(new PopStateEvent("popstate", { state: {} })); }, `/app/c/${id}`);
    await page.waitForFunction(([was, title]) => !location.pathname.endsWith(was!) || document.querySelector("h1 .sr")?.textContent === title, [id, title]);
    // It lives on the page of a feature, which has tests of its own.
    if (!page.url().includes(`/app/c/${id}`)) continue;
    await page.waitForFunction(() => !document.querySelector("main .loading"));
    const inside = page.getByRole("main"), more = inside.getByRole("button", { name: "More", exact: true }).or(inside.getByRole("button", { name: "What it does" }));
    await more.or(page.locator("main a.button")).first().waitFor();
    if (await more.count()) await setMore(page);
    const drawn = await page.evaluate(() => ({
      unknown: [...document.querySelectorAll("[data-unknown-kind]")].map((e) => e.getAttribute("data-unknown-kind")),
      form: !!document.querySelector("main form"),
      own: !!document.querySelector('main a.button[href^="/"]') && !document.querySelector("main form"),
      unnamed: [...document.querySelectorAll<HTMLInputElement>("main form :is(input,select,textarea)")].filter((e) => !e.labels?.length && !e.getAttribute("aria-label") && e.type !== "hidden").length,
      wide: document.documentElement.scrollWidth - innerWidth,
    }));
    if (drawn.own) own.push(id);
    else if (!drawn.form) wrong.push(`${id}: no form`);
    if (drawn.unknown.length) wrong.push(`${id}: unknown kind ${drawn.unknown.join(", ")}`);
    if (drawn.unnamed) wrong.push(`${id}: ${drawn.unnamed} boxes without a name`);
    if (drawn.wide) wrong.push(`${id}: ${drawn.wide} px too wide`);
  }
  console.log(`${all.length} services drawn; with a page of their own: ${own.join(", ") || "none"}`);
  expect(wrong).toEqual([]);
  expect(heard.filter((h) => !REFUSED.test(h))).toEqual([]);
});

test("Back shows the answer and the values of the same run", async ({ page }) => {
  await signIn(page);
  await page.goto("/app/c/risk.futures_size");
  await expect(page.getByRole("status").filter({ hasText: "The answer is here." })).toBeAttached({ timeout: 20_000 });
  const first = page.url(), entry = page.getByRole("textbox", { name: "Entry" });
  await expect(entry).toHaveValue("24,000");
  await entry.fill("24050");
  await page.getByRole("button", { name: "Work it out" }).click();
  await expect(page).not.toHaveURL(first);
  await expect(page).toHaveURL(/result=/);
  await expect(entry).toHaveValue("24,050");
  const asked = page.url();
  // On to another page and back.
  await page.getByRole("main").getByRole("link", { name: "All services" }).click();
  await expect(page.getByRole("searchbox", { name: "Find a service" })).toBeVisible();
  await page.goBack();
  await expect(page).toHaveURL(asked);
  await expect(entry).toHaveValue("24,050");
});

test("a day that does not exist is a fault and is not left out in silence", async ({ page }) => {
  await signIn(page);
  await page.goto("/app/c/data.prices?symbol=INFY");
  const form = await setMore(page), start = form.getByLabel(/^Start/).first();
  await start.focus();
  await page.keyboard.type("31");
  let sent = 0;
  page.on("request", (r) => { if (r.method() === "POST" && r.url().includes("/api/forms/")) sent++; });
  await form.getByRole("button", { name: "Work it out" }).click();
  await expect(form.getByRole("alert").filter({ hasText: "Start is not a whole day that exists." })).toBeVisible();
  expect(sent).toBe(0);
});
