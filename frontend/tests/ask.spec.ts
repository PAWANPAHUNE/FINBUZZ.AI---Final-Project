import { expect, test, type Page } from "@playwright/test";
import { complaints, noBarrier, signIn } from "./help";

// Still pages: a word that is just coming in has no contrast yet.
test.use({ contextOptions: { reducedMotion: "reduce" } });

const SHOTS = process.env.FINBUZZ_SHOTS;
const shot = async (page: Page, name: string) => { if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true }); };
const wide = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
const box = (page: Page) => page.getByRole("textbox", { name: "Your question" });
const answer = (page: Page) => page.getByRole("region", { name: "The answer" });
const open = (page: Page, name: string) => page.locator("summary", { hasText: name }).first().click();

for (const [width, height, look] of [[1440, 900, "light"], [768, 1024, "dark"], [360, 780, "light"]] as const) {
  test(`a question by keyboard, and its answer below it, at ${width}`, async ({ page }) => {
    const heard = complaints(page);
    await page.emulateMedia({ colorScheme: look });
    await page.setViewportSize({ width, height });
    await signIn(page);
    await page.goto("/app/ask");
    await noBarrier(page);
    await shot(page, `ask-form-${width}-${look}`);
    await box(page).focus();
    await page.keyboard.type("What do 100 shares at 1,500 cost?");
    await page.keyboard.press("Control+Enter");
    await expect(page).toHaveURL(/\/app\/ask\?result=[0-9a-f-]{36}$/);
    // The first question reads the notes with a model that must be loaded first.
    await expect(answer(page)).toBeFocused({ timeout: 20_000 });
    await expect(answer(page).getByText("₹1,50,000")).toBeVisible();
    await expect(answer(page).getByRole("link", { name: /₹1,50,000 \(from r1/ })).toBeVisible();
    await noBarrier(page);
    expect(await wide(page)).toBe(0);
    await shot(page, `ask-answer-${width}-${look}`);
    // The address opens the same answer again.
    await page.reload();
    await expect(answer(page).getByText("₹1,50,000")).toBeVisible();
    expect(heard).toEqual([]);
  });
}

test("only an explanation: nothing is looked up, and the page says so", async ({ page }) => {
  await signIn(page);
  await page.goto("/app/ask");
  await box(page).fill("What do 100 shares at 1,500 cost?");
  await open(page, "Files, and how to think");
  await page.getByRole("checkbox", { name: /Only explain or calculate/ }).check();
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(answer(page).getByText(/Nothing was looked up/)).toBeVisible();
  await open(page, "Was it right?");
  await page.getByRole("button", { name: "It is wrong" }).click();
  await expect(page.getByText("You marked it wrong.")).toBeVisible();
  const run = /result=([0-9a-f-]{36})/.exec(page.url())![1]!;
  await page.goto(`/app/runs/${run}`);
  await page.getByText("Every step as a table").click();
  await noBarrier(page);
  await shot(page, "run-plain");
  await page.getByRole("link", { name: "Repeat this from the record" }).click();
  await expect(page.getByText("everything came out the same")).toBeVisible();
});

test("a file goes along by its id: its name is nowhere in an address", async ({ page }) => {
  await signIn(page);
  await page.goto("/app/ask");
  const asked: string[] = [];
  page.on("request", (r) => asked.push(r.url()));
  await box(page).fill("What do 100 shares at 1,500 cost?");
  await open(page, "Files, and how to think");
  await page.locator("summary", { hasText: /^Files(?!, and)/ }).click();
  await page.getByLabel("Add a file").setInputFiles({ name: "salary of Asha.csv", mimeType: "text/csv", buffer: Buffer.from("month,amount\n2026-11,1\n") });
  await expect(page.getByRole("checkbox", { name: /Only explain or calculate/ })).toBeDisabled();
  await noBarrier(page);
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(answer(page).getByText("₹1,50,000")).toBeVisible();
  expect(asked.concat(page.url()).filter((u) => /salary|asha/i.test(u))).toEqual([]);
  await page.goto(page.url().replace("/app/ask?result=", "/app/runs/"));
  await page.getByRole("button", { name: /^Context/ }).click();
  await expect(page.getByRole("main").getByText("salary of Asha.csv").first()).toBeVisible();
  // The next journey begins without files, and a deleted one is said to be deleted.
  await page.goto("/app/harness/files");
  await page.getByRole("button", { name: "Delete salary of Asha.csv" }).click();
  await page.getByRole("button", { name: "Yes, delete salary of Asha.csv" }).click();
  await expect(page.getByText(/No files yet\./)).toBeVisible();
});

test("no answer, and an answer in Hindi, say what they are", async ({ page }) => {
  await signIn(page);
  for (const [question, says] of [["This gets no answer", /The model gave no answer/], ["किस्त कितनी है?", /मासिक किस्त/]] as const) {
    await page.goto("/app/ask");
    await box(page).fill(question);
    await page.getByRole("button", { name: "Ask", exact: true }).click();
    await expect(page.getByRole("main").getByText(says).first()).toBeVisible();
    await noBarrier(page);
  }
  await page.goto("/app/harness/runs");
  await expect(page.getByRole("link", { name: /This gets no answer/ })).toContainText("No answer");
  await noBarrier(page);
  await shot(page, "runs");
});
