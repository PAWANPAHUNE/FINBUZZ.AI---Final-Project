import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";

export const PASSWORD = "correct horse battery staple";

export async function signIn(page: Page, email = "founder@example.com"): Promise<void> {
  await page.goto("/sign-in");
  await page.locator('[name="email"]').fill(email);
  await page.locator('[name="password"]').fill(PASSWORD);
  await page.locator('[name="password"]').press("Enter");
  await page.waitForURL((url) => url.pathname !== "/sign-in");
}

/** What a person with a screen reader, a keyboard or weak sight would stumble over. */
export async function noBarrier(page: Page): Promise<void> {
  // A word that is still coming in is pale for a moment. What moves for ever, or with the scroll, is not waited for.
  await page.evaluate(() => Promise.race([
    Promise.allSettled(document.getAnimations().filter((a) => a.timeline === document.timeline && a.effect?.getComputedTiming().endTime !== Infinity).map((a) => a.finished)),
    new Promise((over) => setTimeout(over, 4000)),
  ]).then(() => undefined));
  const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  expect(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
}

/** The test browser draws without a graphics chip and says so when the metal is copied. */
const SLOW_CHIP = /GL Driver Message .* GPU stall due to ReadPixels/;

/** Every message of the browser's console and every refusal of the content policy. */
export function complaints(page: Page): string[] {
  const heard: string[] = [];
  page.on("console", (m) => { if ((m.type() === "error" || m.type() === "warning") && !SLOW_CHIP.test(m.text())) heard.push(m.text()); });
  page.on("pageerror", (e) => heard.push(e.message));
  return heard;
}
