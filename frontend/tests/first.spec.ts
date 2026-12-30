import { expect, test } from "@playwright/test";
import { complaints, noBarrier, signIn } from "./help";

/** The first visit, whole: one question, a yes of the person, and four steps on the real pages. */
for (const [width, height] of [[1440, 900], [390, 844]] as const) {
  test(`the first visit asks, saves the example only after a yes, and shows four pages at ${width}`, async ({ page }) => {
    test.setTimeout(90_000);
    const heard = complaints(page);
    await page.setViewportSize({ width, height });
    await signIn(page);
    await page.goto("/app");
    const main = page.getByRole("main"), guide = page.getByRole("region", { name: "Shown round" });
    const saved = async () => page.evaluate(async () => {
      const { id } = await (await fetch("/api/capabilities/portfolio.list/runs", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ given: {} }) })).json() as { id: string };
      for (;;) {
        const run = await (await fetch(`/api/runs/${id}`)).json() as { status: string; result: unknown };
        if (!["queued", "running", "paused"].includes(run.status)) return JSON.stringify(run.result).includes("Made-up example");
        await new Promise((r) => setTimeout(r, 100));
      }
    });
    await expect(main.getByRole("heading", { level: 1 })).toContainText("Where shall we begin?");
    await noBarrier(page);
    await main.getByRole("button", { name: "Look round" }).click();
    // Nothing is written before the yes, and the page never says yes for the person.
    const yes = main.getByRole("button", { name: "Yes, do exactly this" });
    await expect(yes).toBeVisible({ timeout: 20_000 });
    expect(await saved()).toBe(false);
    await noBarrier(page);
    await yes.click();
    await expect(guide).toContainText("Read your day.", { timeout: 20_000 });
    expect(await saved()).toBe(true);
    for (const [address, says] of [["/app/portfolio", "Look at one risk."], ["/app/agents", "Hand over a job."], ["/app/harness", "See what agents may do."]] as const) {
      await guide.getByRole("link", { name: /^Next/ }).click();
      await expect(page).toHaveURL(address);
      await expect(guide).toContainText(says);
      expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
    }
    await guide.getByRole("button", { name: "Done" }).click();
    await expect(page.getByRole("status").filter({ hasText: "You find this again under Settings" })).toBeVisible();
    // It is over for good, and found again where it said. There the example goes away, after a yes.
    await page.goto("/app/settings");
    await expect(guide).toHaveCount(0);
    await main.getByRole("link", { name: /Show me round|shown round/i }).first().click();
    await main.getByRole("button", { name: "Take the made-up example away" }).click();
    await yes.click();
    await expect(main.getByRole("button", { name: "Look round" })).toBeVisible({ timeout: 20_000 });
    expect(await saved()).toBe(false);
    expect(heard).toEqual([]);
  });
}
