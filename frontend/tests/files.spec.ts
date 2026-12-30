import { expect, test } from "@playwright/test";
import { complaints, noBarrier, signIn } from "./help";

test("a file is added, kept here, opened to a model, taken back and deleted", async ({ page }) => {
  const heard = complaints(page);
  await signIn(page);
  await page.goto("/app/harness/files");
  await expect(page.getByText(/No files yet\./)).toBeVisible();
  await page.getByLabel("File", { exact: true }).setInputFiles({ name: "made-up.csv", mimeType: "text/csv", buffer: Buffer.from("symbol,quantity\nINFY,10\n") });
  await noBarrier(page);
  await page.getByRole("button", { name: "Add this file" }).click();
  // Two sides of one fence: a file lies on the one or on the other.
  const here = page.getByRole("region", { name: "Stays on this computer" }), open = page.getByRole("region", { name: "Groq and Claude may read" });
  const row = page.getByRole("listitem").filter({ hasText: "made-up.csv" });
  await expect(here).toContainText("made-up.csv");
  await noBarrier(page);
  await row.getByRole("button", { name: /Let a model read it/ }).click();
  await expect(open).toContainText("made-up.csv");
  await expect(here).not.toContainText("made-up.csv");
  await row.getByRole("button", { name: /Keep it here/ }).click();
  await expect(here).toContainText("made-up.csv");
  const saved = page.waitForEvent("download");
  await row.getByRole("link").click();
  expect((await saved).suggestedFilename()).toBe("made-up.csv");
  await row.getByRole("button", { name: /^Delete/ }).click();
  await expect(page.getByRole("group", { name: "Delete made-up.csv?" })).toContainText("No run rests on it.");
  await noBarrier(page);
  await page.getByRole("button", { name: /^Yes, delete/ }).click();
  await expect(page.getByText(/No files yet\./)).toBeVisible();
  expect(heard).toEqual([]);

  // A program is refused, in words.
  await page.getByLabel("File", { exact: true }).setInputFiles({ name: "empty.pdf", mimeType: "application/pdf", buffer: Buffer.from("") });
  await page.getByRole("button", { name: "Add this file" }).click();
  await expect(page.getByRole("alert")).toContainText("Not added");
});
