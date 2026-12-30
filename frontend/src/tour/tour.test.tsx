import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router";
import { afterEach, expect, test, vi } from "vitest";
import { api } from "../api/client";
import type { Service } from "../api/types";
import { answerOf } from "../lib/answer";
import { answered, made, put, table, world } from "../workspaces/world";
import { exampleOf } from "./examples";
import type { Feature, Used } from "./features";
import type { ReliefData } from "./field";
import { AboutRelief, Relief } from "./Relief";
import { Sector } from "./Sector";
import { TourPage } from "./TourPage";
import { tryIt } from "./tryIt";
import { fitting, MOMENTS, REST, waysOf } from "./wants";

// jsdom has no canvas, and the library of the chart asks for one a frame later, outside of any test.
vi.mock("../charts/TimeChart", () => ({ default: () => null }));

afterEach(() => vi.restoreAllMocks());

// ---------- The relief ----------

const land = (more: Partial<ReliefData> = {}): ReliefData => ({
  status: "ok", reason: "", run: "r1", day: "2026-12-24", retrieved_at: "2026-12-26T04:27:00+05:30", sources: ["Yahoo Finance"], made_up: false, left_out: ["Nifty Media"],
  weeks: ["2026-12-10", "2026-12-17", "2026-12-24"],
  sectors: [{ symbol: "NIFTYPHARMA", name: "Nifty Pharma", ahead: [1, 4, 8.61] }, { symbol: "NIFTYIT", name: "Nifty IT", ahead: [2, null, -1] }, { symbol: "NIFTYMETAL", name: "Nifty Metal", ahead: [-3, -9, -20.52] }],
  ...more,
} as ReliefData);
const drawn = (data: ReliefData, onOpen: (symbol: string) => void = () => {}) => {
  world.pages["/api/tour/relief"] = data;
  return put(<><Relief onOpen={onOpen} /><AboutRelief /></>);
};
const NONE = { status: "none", reason: "The sectors have not been worked out yet", run: null, day: null, retrieved_at: null, sources: [], weeks: [], sectors: [], left_out: [] } as unknown as ReliefData;

test("without figures nothing is drawn: it says why, runs the service, and then the land stands there", async () => {
  drawn(NONE);
  expect(await screen.findByText("The sectors have not been worked out yet.")).toBeTruthy();
  expect(screen.queryByRole("slider")).toBeNull();
  expect(document.querySelector("canvas, svg[class*=flat]")).toBeNull();
  world.pages["/api/tour/relief"] = land();
  await userEvent.click(screen.getByRole("button", { name: "Work out the sectors" }));
  expect(world.started).toEqual([{ capability: "sectors.rotation", given: { index: "NIFTY50" } }]);
  expect(await screen.findByRole("slider", {}, { timeout: 4000 })).toBeTruthy();
});

test("a run that gave no answer says its reason and can be tried again", async () => {
  world.work = () => ({ status: "done", state: "No answer", reason: "the source does not answer", result: null });
  drawn(NONE);
  await userEvent.click(await screen.findByRole("button", { name: "Work out the sectors" }));
  expect((await screen.findByRole("alert", {}, { timeout: 4000 })).textContent).toContain("the source does not answer");
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(screen.getByRole("button", { name: "Work out the sectors" })).toBeTruthy();
});

test("the highest and the lowest of the newest week are read out, and the keys go over the land", async () => {
  const opened: string[] = [];
  drawn(land(), (symbol) => opened.push(symbol));
  const slider = await screen.findByRole("slider");
  expect(slider.getAttribute("aria-valuetext")).toBe("Nifty Pharma, week to 24 Dec 2026: +8.61% against the Nifty 50");
  expect(screen.getByText(/Lowest is Nifty Metal with −20\.52%/)).toBeTruthy();
  slider.focus();
  await userEvent.keyboard("{ArrowUp}");
  expect(slider.getAttribute("aria-valuetext")).toMatch(/^Nifty Pharma, week to 17 Dec 2026: \+4% /);
  // Nifty IT has no price in that week, so the key goes on to the next sector that has one.
  await userEvent.keyboard("{ArrowRight}");
  expect(slider.getAttribute("aria-valuetext")).toMatch(/^Nifty Metal, week to 17 Dec 2026: −9% /);
  await userEvent.keyboard("{End}{Enter}");
  expect(opened).toEqual(["NIFTYMETAL"]);
});

test("the table of all figures is one key away, and an open week says so", async () => {
  drawn(land());
  (await screen.findByRole("slider")).focus();
  await userEvent.keyboard("t");
  const rows = within(await screen.findByRole("table")).getAllByRole("row");
  expect(rows).toHaveLength(4);
  expect(rows[1]!.textContent).toBe("24 Dec 2026+8.61%−1%−20.52%");
  expect(rows[2]!.textContent).toContain("not known");
});

test("without WebGL it is the same land as a flat map, without a button to turn it", async () => {
  drawn(land());
  await screen.findByRole("slider");
  expect(document.querySelector("svg .contour")).toBeTruthy();
  expect(document.querySelector("canvas")).toBeNull();
  expect(screen.queryByRole("button", { name: "Turn left" })).toBeNull();
});

test("old and made-up figures are marked, and the margin names source, day and what is missing", async () => {
  drawn(land({ status: "stale", made_up: true }));
  expect(await screen.findByText("Old figures")).toBeTruthy();
  expect(screen.getByText("Made-up data")).toBeTruthy();
  expect(screen.getByText(/Closing prices up to 24 Dec 2026, from Yahoo Finance/)).toBeTruthy();
  expect(screen.getByText("Without three months of prices: Nifty Media.")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Work it out again" })).toBeTruthy();
});

// ---------- What a person wants ----------

const services = (...ids: string[]): Service[] => [{ name: "All", capabilities: ids.map((id) => ({ id, title: `Title of ${id}`, does: "Does something" })) }] as unknown as Service[];

test("a want is shown only with services of this build, and a new service without a sentence too", () => {
  const ways = waysOf(MOMENTS, services("tax.india", "brand.new"));
  expect(ways.flatMap((m) => m.ways.flatMap((w) => w.does.map((c) => c.id)))).toEqual(["tax.india", "brand.new"]);
  expect(ways.at(-1)).toMatchObject({ moment: REST, ways: [{ want: "Title of brand.new" }] });
});

test("what somebody types leads to the service that does it", () => {
  const every = waysOf(MOMENTS, services(...MOMENTS.flatMap((m) => m.wants.flatMap((w) => w.services))));
  const best = (typed: string) => fitting(typed, every).slice(0, 3).flatMap((w) => w.does.map((c) => c.id));
  for (const [typed, id] of [
    ["I want to know if I can afford this trade", "risk.position_size"], ["how much tax do i owe", "tax.india"], ["is the market healthy, breadth", "market.breadth"],
    ["retirement", "goals.retire"], ["shares that pay dividends", "income.value_screen"], ["stop all orders", "risk.stop_orders"],
  ] as const) {
    expect.soft(best(typed), typed).toContain(id);
  }
  expect(fitting("zzzz", every)).toEqual([]);
});

// ---------- The guide ----------

const used = (id: string, there = true, more: Partial<Used> = {}): Used => ({ id, there, title: there ? `Title of ${id}` : "", does: there ? "Does something" : "", slow: false, writes: false, ...more });
const feature = (key: string, there: boolean, more: Partial<Feature> = {}): Feature => ({
  key, title: `Feature ${key}`, promise: `Promise of ${key}`, example: `${key}.one`, example_note: "Made-up trades", first: null, services: [used(`${key}.one`, there), used(`${key}.two`, there)],
  give: ["A price"], get: ["A figure"], how: ["One", "Two", "Three"], also: ["More", "Else"], built_with: [{ name: "PostgreSQL", why: "Keeps it" }], limits: ["Not everything"], ...more,
});
const guide = (features: Feature[], at = "") => {
  history.replaceState(null, "", "/");
  world.pages["/api/tour"] = { features };
  return put(<Routes location={`/app/tour${at}`}><Route path="/app/tour/:key?" element={<TourPage />} /></Routes>);
};

test("a page says what one gives, gets, how, what else, what it is built with and its limits", async () => {
  guide([feature("journal", true), feature("gone", false), feature("gym", true)], "/journal");
  expect(await screen.findByRole("heading", { level: 1, name: "Feature journal" })).toBeTruthy();
  for (const name of ["You give", "You get", "How it works", "Also possible", "Built with", "Limits", "Its services"]) expect(screen.getByRole("heading", { name })).toBeTruthy();
  const example = await screen.findByRole("region", { name: "Example" });
  await waitFor(() => expect(example.textContent).toContain("3 of 5 finished trades made money"));
  expect(example.textContent).toContain("Made-up trades");
  // The next one is a feature that is there.
  expect(screen.getByRole("link", { name: "Next in the guide: Feature gym" }).getAttribute("href")).toBe("/app/tour/gym");
});

test("a feature that is not built yet says so and offers nothing to press", async () => {
  guide([feature("find", false)], "/find");
  expect((await screen.findByText("This is not in your Finbuzz yet.")).closest("[class*=band]")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Try it" })).toBeNull();
  expect(screen.getAllByText("not here yet")).toHaveLength(2);
});

test("what is needed once before stands beside the button", async () => {
  guide([feature("practice", true, { first: used("practice.open", true, { title: "Open a practice account" }) })], "/practice");
  expect((await screen.findByRole("link", { name: "Open a practice account" })).getAttribute("href")).toBe("/app/c/practice.open");
});

test("a guide without its texts says why, and the rest of the page works", async () => {
  world.services = [{ id: "tax.india", title: "Indian tax", writes: false, fields: [] }];
  world.pages["/api/tour/relief"] = land();
  put(<Routes location="/app/tour"><Route path="/app/tour/:key?" element={<TourPage />} /></Routes>);
  expect(await screen.findByText(/no such run/)).toBeTruthy();
  expect(await screen.findByRole("searchbox", { name: "What do you want to do?" })).toBeTruthy();
});

test("the guide is a map with one route: keys walk it, a part of the day begins at its first place, Enter opens", async () => {
  localStorage.clear();
  guide([feature("day", true), feature("market", true), feature("portfolio", true), feature("gym", true)]);
  const map = await screen.findByRole("slider", { name: "The route through Finbuzz" });
  expect(map.getAttribute("aria-valuetext")).toBe("In the morning: Today, 2 services");
  map.focus();
  await userEvent.keyboard("{ArrowRight}{ArrowRight}");
  expect(map.getAttribute("aria-valuetext")).toBe("What you own: What I own, 2 services");
  await userEvent.click(screen.getByRole("button", { name: "Handing it over" }));
  expect(map.getAttribute("aria-valuenow")).toBe("4");
  expect(screen.getByRole("button", { name: "Next stop" }).hasAttribute("disabled")).toBe(true);
  expect(screen.getByRole("button", { name: "Open Agents" })).toBeTruthy();
  // Every place stands in a list too, one press away, for who does not see the map.
  await userEvent.click(screen.getByRole("button", { name: "Every page as a list" }));
  expect(screen.getAllByRole("link").map((l) => l.getAttribute("href"))).toEqual(["day", "market", "portfolio", "gym"].map((k) => `/app/tour/${k}`));
  expect(screen.getByRole("link", { name: /^Health of the market/ }).textContent).toContain("Is the whole market rising");
});

test("what one types takes the place of the map, and an empty box brings it back", async () => {
  world.services = [{ id: "tax.india", title: "Indian tax", writes: false, fields: [] }];
  guide([feature("day", true), feature("market", true)]);
  await screen.findByRole("slider");
  await userEvent.type(screen.getByRole("searchbox"), "tax");
  expect(await screen.findByRole("region", { name: "What does this" })).toBeTruthy();
  expect(screen.queryByRole("slider")).toBeNull();
  await userEvent.clear(screen.getByRole("searchbox"));
  expect(screen.getByRole("slider")).toBeTruthy();
});

test("the guide goes on at the first place that was not opened yet", async () => {
  localStorage.setItem("finbuzz.guide.been", JSON.stringify(["day"]));
  guide([feature("day", true), feature("market", true)]);
  expect((await screen.findByRole("slider", { name: "The route through Finbuzz" })).getAttribute("aria-valuenow")).toBe("2");
});

test("a sector says its name and leaves out what is not known of it", async () => {
  world.pages["/api/tour/relief"] = land();
  world.runs.set("r1", made("r1", "sectors.rotation", {}, "2026-12-26T00:00:00Z", answered("", { tables: [
    table("Sectors, strongest of three months first", ["Sector", "3 months", "Shares in an uptrend"], ["Nifty Pharma", 17, null], ["Nifty Metal", -9, 22]),
  ] })));
  put(<Sector symbol="NIFTYPHARMA" />);
  expect(await screen.findByText("3 months")).toBeTruthy();
  expect(screen.queryByText("Shares in an uptrend")).toBeNull();
  expect(screen.queryByText("not known")).toBeNull();
  expect(await screen.findByRole("heading", { name: "Nifty Pharma against the Nifty 50, week by week" })).toBeTruthy();
});

test("a sector from the address opens under the land, and an unknown one says so", async () => {
  history.replaceState(null, "", "/");
  world.pages["/api/tour"] = { features: [] };
  world.pages["/api/tour/relief"] = land();
  world.runs.set("r1", made("r1", "sectors.rotation", {}, "2026-12-26T00:00:00Z", answered("")));
  put(<><Sector symbol="NIFTYMETAL" /><Sector symbol="NOPE" /></>);
  expect(await screen.findByRole("region", { name: "Nifty Metal" })).toBeTruthy();
  expect(screen.getByText(/There is no sector with the sign NOPE/)).toBeTruthy();
});

// ---------- The examples ----------

const KEYS = Object.keys(import.meta.glob("./examples/*.json")).map((p) => /(\w+)\.json/.exec(p)![1]!);

test("every example is a whole answer, marked by what it is, and holds no id of a person", async () => {
  expect(KEYS.length).toBeGreaterThanOrEqual(17);
  for (const key of KEYS) {
    const example = await exampleOf(key);
    expect(answerOf(example!), key).toBeTruthy();
    expect(JSON.stringify(example), key).not.toMatch(/[0-9a-f]{8}-[0-9a-f]{4}-|@|finbuzz\.local/);
    for (const [title, here, all] of example!.cut) expect(here, `${key}: ${title}`).toBeLessThan(all);
  }
  expect(await exampleOf("nothing")).toBeNull();
});

// ---------- Try it ----------

test("Try it sends no value of its own and opens the page where the answer will stand", async () => {
  const started = vi.spyOn(api, "tryFeature").mockResolvedValueOnce({ id: "run 1", opens: "market.breadth" }).mockResolvedValueOnce({ id: "run-2", opens: "data.prices" });
  expect(await tryIt("market")).toBe("/app/research/market?look=market.breadth&result=run%201");
  expect(await tryIt("journal")).toBe("/app/c/data.prices?result=run-2");
  expect(started.mock.calls).toEqual([["market"], ["journal"]]);
});

test("what only a person can start says why, with the way there, and is no fault", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: { why: "You have no saved portfolio yet.", opens: "portfolio.save" } }), { status: 409 })));
  const error = await tryIt("portfolio").catch((e: unknown) => e);
  expect(error).toMatchObject({ status: 409, message: "You have no saved portfolio yet.", opens: "portfolio.save" });
});
