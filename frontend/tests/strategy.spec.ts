import { expect, test, type Page } from "@playwright/test";
import { complaints, noBarrier, signIn } from "./help";

const SHOTS = process.env.FINBUZZ_SHOTS;
const wide = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
const answer = (page: Page) => page.getByRole("region", { name: "Result" });

/** Opens a part of the page that stands behind "More". */
async function open(page: Page, part: string): Promise<void> {
  const main = page.getByRole("main"), more = main.getByRole("button", { name: "More", exact: true }), wanted = main.getByRole("button", { name: part, exact: true });
  // The page before may still be leaving, and takes its own "More" with it: then it is pressed again.
  await expect(async () => {
    if (!(await wanted.isVisible())) await more.click({ timeout: 1_000 });
    await wanted.click({ timeout: 1_000 });
  }).toPass({ timeout: 20_000 });
}

async function describeIt(page: Page, words: string): Promise<void> {
  await signIn(page);
  await page.goto("/app/c/strategy.from_words");
  await page.getByRole("textbox", { name: /^Words/ }).fill(words);
  await page.getByRole("button", { name: "Ask an AI" }).click();
  // The first job of a fresh server takes longer than the usual five seconds on a busy Mac.
  await expect(page.getByRole("status").filter({ hasText: "The answer is here." })).toBeAttached({ timeout: 20_000 });
}

for (const [width, height, look] of [[1440, 900, "light"], [768, 1024, "dark"], [360, 780, "light"]] as const) {
  test(`an open point is closed by a press, and the rules go on to a test at ${width} in ${look}`, async ({ page }) => {
    test.setTimeout(90_000);
    const heard = complaints(page);
    // Without motion, so that no colour is measured half way.
    await page.emulateMedia({ colorScheme: look, reducedMotion: "reduce" });
    await page.setViewportSize({ width, height });
    await describeIt(page, "golden cross on tata motors");
    const seen = async (name: string) => {
      await noBarrier(page);
      expect(await wide(page)).toBe(0);
      if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}-${width}-${look}.png`, fullPage: true });
    };
    const show = page.getByRole("button", { name: "Show the finished rules" });
    await expect(show).toBeDisabled();
    await expect(answer(page)).toContainText("You wrote “golden cross”.");
    // Nothing is chosen for the person.
    await expect(answer(page).locator('[aria-pressed="true"]')).toHaveCount(0);
    await seen("choose");

    await page.getByRole("button", { name: /^20 days over 50 days/ }).click();
    // What the opposite is depends on the first choice, and the button says it.
    await expect(page.getByRole("button", { name: /^When the reason to buy is gone/ })).toContainText("over 20 days is below the average of the close over 50 days");
    await page.getByRole("button", { name: /^A fixed stop/ }).click();
    await expect(show).toBeDisabled();
    await expect(page.getByRole("textbox", { name: "A fixed stop: How many percent?" })).toBeFocused();
    await page.keyboard.type("8");
    await seen("chosen");
    await page.keyboard.press("Enter");

    await expect(answer(page)).toContainText("These are your words as exact rules.");
    await expect(answer(page)).toContainText("Sells when the price falls 8% below the purchase price.");
    await open(page, "Every figure");
    await expect(answer(page)).toContainText("you chose: 20 days over 50 days");
    // The boxes above belong to this answer.
    await page.getByRole("button", { name: "Set more" }).click();
    await expect(page.getByRole("textbox", { name: /^Chosen/ })).toHaveValue(/^golden-cross: 20-over-50\nsell: stop 8\nform: [0-9a-f]{10}$/);
    await seen("rules");

    const address = page.url();
    await page.getByRole("link", { name: "Test it on past prices" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Backtest a strategy" })).toBeVisible();
    await open(page, "Set more");
    await expect(page.getByRole("textbox", { name: /^Strategy/ })).toHaveValue(/enter: golden_cross\n[^]*stop_percent/);
    await expect(page).toHaveURL(/\/app\/c\/backtest\.run\?rules=[0-9a-f-]{36}$/);
    await page.goto(address);
    await page.getByRole("link", { name: "Save it" }).click();
    await open(page, "Set more");
    await expect(page.getByRole("textbox", { name: /^Strategy/ })).toHaveValue(/enter: golden_cross/);
    await page.getByRole("textbox", { name: "Name", exact: true }).first().fill(`Crosses ${width}`);
    await page.getByRole("button", { name: "Look over what changes" }).first().click();
    await page.getByRole("button", { name: "Yes, do exactly this" }).click();
    await expect(answer(page)).toContainText(`Crosses ${width}`);
    expect(heard).toEqual([]);
  });
}

test("one open point takes one press, with the keyboard alone", async ({ page }) => {
  await describeIt(page, "agar stock 5% gire to kharido aur 5% badhe to becho, nifty 50");
  const choice = page.getByRole("button", { name: /^From the high of 20 days/ });
  await choice.focus();
  await page.keyboard.press("Enter");
  await expect(answer(page)).toContainText("These are your words as exact rules.");
  await expect(answer(page)).toContainText("Sells when the price rises 5% above the purchase price.");
});

test("a short sale is a no, with the opposite bet to try", async ({ page }) => {
  await describeIt(page, "I want to short Reliance when it falls below 20 DMA");
  await expect(answer(page)).toContainText("A short sale cannot be tested here");
  await page.getByRole("button", { name: /^Buy at that signal/ }).click();
  await page.getByRole("button", { name: /^After a number of days/ }).click();
  await page.keyboard.type("10");
  await page.getByRole("button", { name: "Show the finished rules" }).click();
  await expect(answer(page)).toContainText("This is the opposite bet of your short sale");
});

test("a figure that cannot be used is refused in words, and asking again brings the choice again", async ({ page }) => {
  await describeIt(page, "golden cross on tata motors");
  await page.getByRole("button", { name: /^50 days over 200 days/ }).first().click();
  await page.getByRole("button", { name: /^A fixed stop/ }).click();
  await page.keyboard.type("120");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("alert")).toContainText("120 cannot be used here. How many percent?");
  await page.getByRole("button", { name: "Ask an AI" }).click();
  await expect(page.getByRole("button", { name: "Show the finished rules" })).toBeVisible();
});

test("rules of somebody else are not read into a box", async ({ page }) => {
  await signIn(page);
  await page.goto("/app/c/backtest.run?rules=00000000-0000-4000-8000-000000000000");
  await expect(page.getByText("The rules could not be read.")).toBeVisible();
  await expect(page.getByRole("region", { name: "Result" })).toHaveCount(0);
});
