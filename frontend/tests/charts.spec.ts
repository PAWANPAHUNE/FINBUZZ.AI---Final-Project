import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";
import { complaints, noBarrier, signIn } from "./help";

const SHOTS = process.env.FINBUZZ_SHOTS;
const RUN = "11111111-1111-4111-8111-111111111111";
const read = (path: string) => JSON.parse(readFileSync(`src/${path}.json`, "utf8")) as Record<string, any>;
type Given = { title: string; x: string[]; series: Record<string, number[]> };
const chartOf = (name: string) => read(`charts/samples/${name}`).chart as Given;

/** The whole answer, below the picture. */
const whole = (page: Page) => page.getByRole("region", { name: "More about this" });

/** An answer of the server with these charts in it. The page, its policy and its code are the real ones. */
async function open(page: Page, names: (string | object)[], status = "ok"): Promise<void> {
  const run = read("capability/samples/portfolio-health");
  Object.assign(run, { id: RUN, ref: "risk.drawdown", input: { given: {} } });
  Object.assign(run.result, { status, provenance_kind: "fixture" });
  Object.assign(run.result.payload, { headline: "Charts of made-up and saved figures", facts: [], tables: [], notes: [], files: [], data: {}, charts: names.map((n) => (typeof n === "string" ? chartOf(n) : n)) });
  await page.route(`**/api/runs/${RUN}`, (route) => route.fulfill({ json: run }));
  // Nor has this made-up run a story of how it was worked out.
  await page.route(`**/api/runs/${RUN}/harness`, (route) => route.fulfill({ json: null }));
  await page.goto(`/app/c/risk.drawdown?result=${RUN}`);
  // The picture holds the first chart. All of them stand under "Every figure".
  await page.getByRole("main").getByRole("button", { name: "More", exact: true }).click();
  await page.getByRole("button", { name: "Every figure" }).click();
  await expect(whole(page).getByRole("figure")).toHaveCount(names.length);
}
const slider = (page: Page, title: string) => whole(page).getByRole("slider", { name: new RegExp(`^${title}`) });
const rupees = (v: number) => `₹${v.toLocaleString("en-IN", { minimumFractionDigits: Number.isInteger(v) ? 0 : 2, maximumFractionDigits: 2 })}`;

test("a price history is read day by day with the arrow keys, and its table holds exactly its days", async ({ page }) => {
  const heard = complaints(page);
  await signIn(page);
  const loaded: string[] = [];
  page.on("request", (r) => { if (r.url().includes("/assets/TimeChart")) loaded.push(r.url()); });
  await page.goto("/app/harness/services");
  expect(loaded).toEqual([]);
  await open(page, ["price-history"]);
  const given = chartOf("price-history"), last = given.x.length - 1, close = given.series.close!;
  const chart = slider(page, given.title);
  await expect(chart.locator("canvas").first()).toBeVisible();
  // The first look is the longest period with room for candles.
  await expect(whole(page).getByRole("group", { name: "Period" }).locator("[aria-pressed=true]")).toHaveCount(1);
  await whole(page).getByRole("group", { name: "Period" }).getByRole("button", { name: "All" }).focus();
  await page.keyboard.press("Tab");
  await expect(chart).toBeFocused();
  await expect(chart).toHaveAttribute("aria-valuetext", new RegExp(`close ${rupees(close[last]!).replace(".", "\\.")}, volume`));
  await page.keyboard.press("ArrowLeft");
  await expect(chart).toHaveAttribute("aria-valuenow", String(last - 1));
  await expect(chart).toHaveAttribute("aria-valuetext", new RegExp(rupees(close[last - 1]!).replace(".", "\\.")));
  await page.keyboard.press("PageDown");
  await expect(chart).toHaveAttribute("aria-valuenow", String(last - 21));
  await page.keyboard.press("Home");
  await expect(chart).toHaveAttribute("aria-valuetext", /^28 Nov 2016: /);
  await page.keyboard.press("Escape");
  await expect(chart).toHaveAttribute("aria-valuenow", String(last));
  if (SHOTS) { await whole(page).getByRole("button", { name: "6 months" }).click(); await page.waitForTimeout(400); await whole(page).getByRole("figure").screenshot({ path: `${SHOTS}/price.png` }); }
  await whole(page).getByText("Figures", { exact: true }).click();
  const table = whole(page).getByRole("table", { name: `Figures of ${given.title}` });
  await expect(table).toHaveAttribute("aria-rowcount", String(given.x.length + 1));
  await expect(table.getByRole("row").nth(1)).toContainText(rupees(given.series.open![0]!));
  await noBarrier(page);
  expect(heard).toEqual([]);
});

test("the pointer, the period and the zoom say the days they show", async ({ page }) => {
  await signIn(page);
  await open(page, ["price-history"]);
  const given = chartOf("price-history"), chart = slider(page, given.title);
  await whole(page).getByRole("button", { name: "1 month" }).click();
  await page.waitForTimeout(350);
  await chart.scrollIntoViewIfNeeded();
  const box = (await chart.boundingBox())!;
  await page.mouse.move(box.x + 6, box.y + 120);
  const first = Number(await chart.getAttribute("aria-valuenow"));
  const day = new Date(given.x.at(-1)!);
  day.setUTCMonth(day.getUTCMonth() - 1);
  expect(given.x[first]! >= day.toISOString().slice(0, 10)).toBe(true);
  expect(given.x[first - 1]! < day.toISOString().slice(0, 10)).toBe(true);
  // The wheel turns the page; only with the control key does it zoom.
  const before = await page.evaluate(() => scrollY);
  await page.mouse.wheel(0, -200);
  await expect.poll(() => page.evaluate(() => scrollY)).not.toBe(before);
  await whole(page).getByRole("button", { name: "All", exact: true }).click();
  await expect(whole(page).getByText("A day is too narrow for a candle here")).toBeVisible();
  await chart.focus();
  for (let n = 0; n < 5; n++) { await page.keyboard.press("+"); await page.waitForTimeout(260); }
  await expect(whole(page).getByText("A day is too narrow for a candle here")).toBeHidden();
});

test("a test's money and its fall are read together: one day, one period", async ({ page }) => {
  await signIn(page);
  await open(page, ["equity", "drawdown", "volatility"]);
  const [money, fall, other] = [slider(page, "Money in the test"), slider(page, "Below the highest"), slider(page, "Volatility")];
  await money.focus();
  for (let n = 0; n < 3; n++) await page.keyboard.press("ArrowLeft");
  const at = String(chartOf("equity").x.length - 4);
  await expect(money).toHaveAttribute("aria-valuenow", at);
  await expect(fall).toHaveAttribute("aria-valuenow", at);
  await expect(other).toHaveAttribute("aria-valuenow", String(chartOf("volatility").x.length - 1));
  await whole(page).getByRole("group", { name: "Period" }).first().getByRole("button", { name: "3 months" }).click();
  await expect(whole(page).getByRole("button", { name: "3 months", pressed: true })).toHaveCount(2);
  // The same day stands at the same place in both, although their axes have words of other lengths.
  await page.waitForTimeout(350);
  const place = async (chart: typeof money) => { const b = (await chart.boundingBox())!; await page.mouse.move(b.x + 400, b.y + 60); return chart.getAttribute("aria-valuenow"); };
  await money.scrollIntoViewIfNeeded();
  const one = await place(money);
  expect(one).not.toBe(String(chartOf("equity").x.length - 1));
  await fall.scrollIntoViewIfNeeded();
  expect(await place(fall)).toBe(one);
});

for (const [width, height, look] of [[1440, 900, "light"], [768, 1024, "dark"], [360, 780, "light"], [360, 780, "dark"]] as const) {
  test(`every kind of chart at ${width} in ${look}: no barrier, nothing too wide`, async ({ page }) => {
    test.setTimeout(90_000);
    const heard = complaints(page);
    await page.emulateMedia({ colorScheme: look });
    await page.setViewportSize({ width, height });
    await signIn(page);
    await open(page, ["price-history", "equity", "drawdown", "volatility", "protect", "retire", "needed", "risk-scatter", "ladder", "fall-bar", "owned-pie", "owned-bar", "sectors-pie", "returns-heat"], "partial");
    await expect(whole(page).locator("canvas").first()).toBeVisible();
    await page.waitForTimeout(500);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBe(0);
    // Partial figures say so on the chart itself.
    for (const chart of await whole(page).getByRole("figure").all()) await expect(chart).toContainText("Partial");
    // No words of a drawing leave it.
    const out = await page.evaluate(() => [...document.querySelectorAll("figure svg.plot")].flatMap((svg) => {
      const s = svg.getBoundingClientRect();
      return [...svg.querySelectorAll("text")].filter((t) => { const b = t.getBoundingClientRect(); return b.left < s.left - 1.5 || b.right > s.right + 1.5; }).map((t) => t.textContent);
    }));
    expect(out).toEqual([]);
    // Scrolled, a button can stand half under the bar at the top, and is then measured too small.
    await page.evaluate(() => scrollTo(0, 0));
    await noBarrier(page);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/charts-${width}-${look}.png`, fullPage: true });
    expect(heard).toEqual([]);
  });
}

test("bars, points and parts are read with the arrow keys and the pointer", async ({ page }) => {
  await signIn(page);
  await open(page, ["fall-bar", "risk-scatter", "owned-pie", "sectors-pie"]);
  const bars = slider(page, "Result at the end");
  await bars.focus();
  await page.keyboard.press("Home");
  await expect(bars).toHaveAttribute("aria-valuetext", "-20%: Do nothing −₹2,61,852.87");
  const pie = slider(page, "What you own");
  await pie.focus();
  await page.keyboard.press("End");
  await expect(pie).toHaveAttribute("aria-valuetext", "Land and houses: Worth ₹65,00,000");
  const points = slider(page, "Share of the money");
  await points.focus();
  await page.keyboard.press("Home");
  await expect(points).toHaveAttribute("aria-valuetext", /^[\d.]+: HDFCBANK [\d.]+%$/);
  await expect(whole(page).getByText("A pie of 8 parts cannot be read, so it is drawn as bars.")).toBeVisible();
});

test("2,500 candles stay smooth when they are pulled and zoomed", async ({ page }) => {
  await signIn(page);
  await open(page, ["price-history"]);
  const chart = slider(page, "Made-up price");
  await whole(page).getByRole("button", { name: "3 years" }).click();
  await page.waitForTimeout(350);
  await chart.scrollIntoViewIfNeeded();
  const box = (await chart.boundingBox())!;
  const day = async () => { await page.mouse.move(box.x + 300, box.y + 151); return Number(await chart.getAttribute("aria-valuenow")); };
  const before = await day();
  await page.evaluate(() => {
    const w = window as unknown as { gaps: number[] };
    w.gaps = [];
    let before = performance.now();
    const step = (now: number) => { w.gaps.push(now - before); before = now; requestAnimationFrame(step); };
    requestAnimationFrame(step);
  });
  await page.mouse.move(box.x + 500, box.y + 150);
  await page.mouse.down();
  for (let n = 0; n < 60; n++) await page.mouse.move(box.x + 500 - n * 5, box.y + 150);
  await page.mouse.up();
  await chart.focus();
  // Each zoom takes 200 ms, so hardly a frame of these is idle.
  for (const key of ["+", "+", "-", "-", "0"]) { await page.keyboard.press(key); await page.waitForTimeout(190); }
  const gaps = (await page.evaluate(() => (window as unknown as { gaps: number[] }).gaps)).sort((a, b) => a - b);
  const slow = gaps[Math.floor(gaps.length * 0.95)]!;
  console.log(`frames: ${gaps.length}, middle ${gaps[gaps.length >> 1]!.toFixed(1)} ms, 95 of 100 under ${slow.toFixed(1)} ms`);
  expect(slow).toBeLessThan(50);
  // It was moved: at 3 years the same place showed another day than now, with all of them in sight.
  expect(await day()).not.toBe(before);
});

test("odd but legal figures are drawn, or say why not, without a complaint of the browser", async ({ page }) => {
  const heard = complaints(page);
  await page.setViewportSize({ width: 700, height: 900 });
  await signIn(page);
  const days = (n: number) => Array.from({ length: n }, (_, k) => new Date(Date.UTC(2026, 0, 1 + k)).toISOString().slice(0, 10));
  const of = (kind: string, x: unknown[], series: object, more: object = {}) => ({ title: `T ${kind} ${Math.random()}`, kind, x, series, unit: "INR", marks: [], ...more });
  const four = (values: (number | null)[]) => ({ open: values, high: values, low: values, close: values });
  const long = "A very long name of a fund with growth, direct plan and reinvestment of all that it pays out";
  await open(page, [
    of("line", days(1), { v: [5] }), of("line", days(2), { v: [5, 5] }), of("line", days(6), { v: [null, null, 3, null, null, null] }), of("area", days(4), { v: [0, 0, 0, 0] }),
    of("line", days(5), { v: [1e13, 2e13, 1.5e13, 3e13, 2e13] }), of("line", days(5), { v: [0.0001, 0.0002, 0.0001, 0.0003, 0.0002] }),
    of("candles", days(3), four([100, null, 100])), of("candles", ["09:15", "09:20", "09:25", "10:00"], four([1, 2, 3, 4]), { marks: [{ y: 2, label: "level" }, { y: 2.01, label: "another level" }] }),
    of("bar", ["one"], { v: [0] }), of("bar", [long, "b"], { v: [1, -2], w: [null, 3] }), of("bar", Array.from({ length: 300 }, (_, n) => `n${n}`), { v: Array.from({ length: 300 }, (_, n) => n - 150) }),
    of("scatter", [1, 1, 1], { a: [2, 2, 2] }), of("scatter", ["a", "b"], { a: [2, null], b: [null, 3] }), of("line", [2, 1, 3], { v: [1, 2, 3] }),
    of("pie", ["a"], { v: [7] }), of("pie", ["a", "b"], { v: [0, 0] }), of("heat", ["a", "b"], { [long]: [null, 0] }), of("heat", ["a"], { r: [1, 2] }), of("line", [], {}),
  ]);
  await expect(whole(page).locator("canvas").first()).toBeVisible();
  await page.waitForTimeout(500);
  await expect(whole(page).getByText("This browser could not draw")).toHaveCount(0);
  // Days without a figure stay on the chart, at both ends.
  const open6 = whole(page).getByRole("figure").nth(2).getByRole("slider");
  await open6.scrollIntoViewIfNeeded();
  const place = (await open6.boundingBox())!;
  for (const [x, n] of [[10, 0], [place.width - 90, 5]] as const) {
    await page.mouse.move(place.x + x, place.y + 60);
    await expect(open6).toHaveAttribute("aria-valuenow", String(n));
  }
  // Every chart that can be read is read to both ends.
  for (const chart of await whole(page).getByRole("slider").all()) {
    await chart.focus();
    for (const key of ["Home", "End", "ArrowRight", "+", "-", "0"]) await page.keyboard.press(key);
    expect(await chart.getAttribute("aria-valuetext")).not.toMatch(/NaN|undefined|Infinity/);
  }
  expect(await whole(page).locator("figure svg").evaluateAll((all) => all.filter((svg) => /NaN|undefined|Infinity/.test(svg.outerHTML)).length)).toBe(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBe(0);
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/odd.png`, fullPage: true });
  expect(heard).toEqual([]);
});

/** What stands on the canvas of a chart: the columns and rows where a colour of the tokens is. */
async function painted(page: Page, title: string, token: string): Promise<{ x: number[]; y: number[]; width: number; height: number }> {
  return slider(page, title).evaluate((box, name) => {
    const probe = document.createElement("canvas").getContext("2d")!;
    probe.fillStyle = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    probe.fillRect(0, 0, 1, 1);
    const want = probe.getImageData(0, 0, 1, 1).data;
    // The largest place of the drawing is the plot; its canvases lie on one another.
    const all = [...box.querySelectorAll("canvas")].sort((a, b) => b.width * b.height - a.width * a.height).slice(0, 2);
    const x = new Set<number>(), y = new Set<number>();
    for (const canvas of all) {
      const { data, width } = canvas.getContext("2d")!.getImageData(0, 0, canvas.width, canvas.height);
      for (let i = 0; i < data.length; i += 4) {
        if (data[i + 3]! > 200 && Math.abs(data[i]! - want[0]!) + Math.abs(data[i + 1]! - want[1]!) + Math.abs(data[i + 2]! - want[2]!) < 24) { x.add((i / 4) % width); y.add(Math.floor(i / 4 / width)); }
      }
    }
    return { x: [...x].sort((a, b) => a - b), y: [...y].sort((a, b) => a - b), width: all[0]!.width, height: all[0]!.height };
  }, token);
}

test("the canvas holds what the figures say: candles, volume, marks, and a gap that stays open", async ({ page }) => {
  await signIn(page);
  const days = Array.from({ length: 9 }, (_, k) => `2026-01-0${k + 1}`);
  await open(page, ["price-history", { title: "Gap", kind: "line", x: days, series: { a: [5, 5, 5, null, null, null, 5, 5, null] }, unit: "INR", marks: [] },
    { title: "Levels", kind: "line", x: days, series: { a: [0, 10, 0, 10, 0, 10, 0, 10, 0] }, unit: "INR", marks: [{ y: 7.5, label: "stop", yours: true }] }]);
  await whole(page).getByRole("button", { name: "6 months" }).click();
  await page.mouse.move(2, 2);
  await page.waitForTimeout(500);
  for (const token of ["--chart-up", "--chart-down", "--chart-volume", "--chart-yours", "--chart-event"]) {
    expect((await painted(page, "Made-up price", token)).x.length, token).toBeGreaterThan(0);
  }
  // Nine places: the line stands over places 1 to 3 and 7 to 8, and nowhere else.
  const line = await painted(page, "Gap", "--chart-1");
  const part = (x: number) => (x / line.width) * 9;
  expect(line.x.filter((x) => part(x) > 2.7 && part(x) < 6.3)).toEqual([]);
  expect(line.x.some((x) => part(x) > 1 && part(x) < 2)).toBe(true);
  expect(line.x.some((x) => part(x) > 7 && part(x) < 7.4)).toBe(true);
  expect(line.x.filter((x) => part(x) > 7.7)).toEqual([]);
  // The level of 7.50 stands three quarters up between the lowest and the highest figure.
  const own = await painted(page, "Levels", "--chart-1"), level = await painted(page, "Levels", "--chart-yours");
  const [top, foot] = [own.y[0]!, own.y.at(-1)!];
  expect((foot - level.y.at(-1)!) / (foot - top)).toBeCloseTo(0.75, 1);
});
