import { expect, test } from "@playwright/test";
import { complaints, noBarrier, PASSWORD, signIn } from "./help";

const ours = (heard: string[]) => heard.filter((s) => !s.includes("GPU stall due to ReadPixels"));

test("the metal stands there, and flows home when the app opens, without loading the page again", async ({ page }) => {
  const heard = complaints(page), pages: string[] = [], asked: string[] = [];
  page.on("request", (r) => { if (r.isNavigationRequest()) pages.push(new URL(r.url()).pathname); else asked.push(new URL(r.url()).pathname); });
  await page.goto("/sign-in");
  await expect(page.locator(".way-metal canvas")).toHaveCount(2, { timeout: 15_000 });
  // Before the sign-in come only code and looks.
  expect(asked.filter((at) => !at.startsWith("/app/assets/") && at !== "/static/icon.svg")).toEqual([]);
  await noBarrier(page);
  await page.getByLabel("Email").fill("founder@example.com");
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByLabel("Password").press("Enter");
  await expect(page.getByRole("main").getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page).toHaveURL("/app");
  expect(pages).toEqual(["/sign-in"]);
  await expect(page.getByRole("navigation", { name: "Places" }).getByRole("link", { name: "Today" })).toHaveAttribute("aria-current", "page");
  // Nothing of the sign-in page stays: no metal, no form, no second room.
  await expect(page.locator(".way-metal, .way-in, .way-room")).toHaveCount(0, { timeout: 10_000 });
  expect(ours(heard)).toEqual([]);
});

test("a wrong password says so and keeps the email, and the right one still opens the app", async ({ page }) => {
  await page.goto("/sign-in");
  await expect(page.locator(".way-metal canvas")).toHaveCount(2, { timeout: 15_000 });
  await page.getByLabel("Email").fill("founder@example.com");
  await page.getByLabel("Password").fill("wrong wrong wrong");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toHaveText("That email and password do not match.");
  await expect(page.getByLabel("Email")).toHaveValue("founder@example.com");
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL("/app");
});

test("with less motion wanted there is a still page, and the plain form signs in", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/sign-in");
  await expect(page.getByLabel("Email")).toBeFocused();
  await signIn(page);
  await expect(page).toHaveURL("/app/");
});

test("when somebody else signs in, the page of the first person empties itself in the other tab, and the readable cookie opens nothing", async ({ browser, baseURL }) => {
  const shared = await browser.newContext({ baseURL: baseURL! }), first = await shared.newPage();
  await signIn(first);
  await first.goto("/app/settings");
  const signedIn = () => first.evaluate(async () => ((await (await fetch("/api/shell")).json()) as { email: string }).email);
  expect(await signedIn()).toBe("founder@example.com");
  // What the page holds in its memory is the first person's. It is gone when the page starts anew.
  await first.evaluate(() => { (window as unknown as { held?: string }).held = "of the first person"; });

  const second = await shared.newPage();
  await shared.clearCookies({ name: "finbuzz_session" });
  await signIn(second, "ravi@example.com");
  await expect.poll(() => first.evaluate(() => (window as unknown as { held?: string }).held ?? "").catch(() => "it loads"), { timeout: 10_000 }).toBe("");
  expect(await signedIn()).toBe("ravi@example.com");

  const cookies = await shared.cookies(), session = cookies.find((c) => c.name === "finbuzz_session")!, who = cookies.find((c) => c.name === "finbuzz_who")!;
  expect([session.httpOnly, session.sameSite, who.httpOnly, who.sameSite]).toEqual([true, "Strict", false, "Strict"]);
  expect(who.value).toMatch(/^[0-9a-f-]{36}$/);
  await shared.close();
  // A stranger who holds only the readable one is nobody.
  const stranger = await browser.newContext({ baseURL: baseURL! });
  await stranger.addCookies([{ name: who.name, value: who.value, url: baseURL! }]);
  expect((await stranger.request.get("/api/runs")).status()).toBe(401);
  await stranger.close();
});
