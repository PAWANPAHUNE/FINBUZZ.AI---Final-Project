import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";
import type { Answer, Run, RunLine } from "../api/types";
import { LookAt, Moves, RanByItself, Worth } from "./DayParts";
import { Changes } from "./ImproveParts";
import { Limits, limitsOf, standing } from "./Limits";
import { marked, minus } from "./Panels";
import { Glance } from "./Glance";
import { choose, usePortfolios } from "./portfolios";
import { candles, since, strategyFile, symbolOf, Trades, type Idea } from "./ShareParts";
import { answered, known, place, put, table, world } from "./world";

const limit = (label: string, status: string, now: string | null, more: object = {}) =>
  ({ label, status, known: now, worst: now, why: "", limit: { what: "one_holding", name: "", least: null, most: "20" }, ...more });

// ---------- The day ----------

test("what to look at: broken limits first, then the journal, and a share leads to its workspace", async () => {
  known("portfolio.health", "portfolio.ideas", "portfolio.momentum");
  world.work = (id) => id === "portfolio.health"
    ? answered("", { data: { own_limits: true, limits: [limit("every single sector: at most 40%", "ok", "30"), limit("every single holding: at most 20%", "broken", "35.85")] } })
    : id === "portfolio.ideas"
    ? answered("", { tables: [table("Ideas and holdings", ["Symbol", "State", "Price", "Stop", "Target", "Look again on"], ["ITC", "nothing to do", 755, 680, 906, null], ["INFY", "the stop is passed", "1050.44", "1092", "1366", null], ["LT", "held without a written idea", 1, null, null, null])] })
    : answered("0 of 8 are weak.", { facts: [{ label: "Weak holdings", value: 0, unit: "", how: "" }] });
  put(<LookAt place={place} />);
  await waitFor(() => expect(screen.getAllByRole("listitem")).toHaveLength(2));
  const [first, second] = screen.getAllByRole("listitem");
  expect(first!.textContent).toContain("Every single holding: your limit is broken");
  expect(first!.textContent).toContain("The largest is 35.85%. Your limit is at most 20%");
  expect(second!.textContent).toContain("Price ₹1,050.44, your stop ₹1,092");
  expect(within(second!).getByRole("link").getAttribute("href")).toBe("/app/research/share/INFY");
});

test("a comparison that failed is never told as nothing to look at", async () => {
  known("portfolio.health", "portfolio.ideas", "portfolio.momentum");
  world.work = (id) => (id === "portfolio.ideas" ? { status: "done", state: "No answer", reason: "no prices" } : answered(""));
  put(<LookAt place={place} />);
  expect(await screen.findByText(/Not everything could be compared/)).toBeTruthy();
  expect(screen.queryByText(/^Nothing\./)).toBeNull();
});

test("with no saved portfolio nothing is asked, and the page says how to begin", async () => {
  known("portfolio.health", "portfolio.ideas", "portfolio.momentum");
  put(<LookAt place={{ ...place, portfolio: "" }} />);
  expect(await screen.findByText("No holdings are saved yet.")).toBeTruthy();
  expect(world.started).toEqual([]);
});

test("a limit that nobody could check, or a partial figure, is never told as nothing to look at", async () => {
  known("portfolio.health", "portfolio.ideas", "portfolio.momentum");
  world.work = (id) => (id === "portfolio.health" ? answered("", { data: { own_limits: true, limits: [limit("a: at most 20%", "not verified", "10", { worst: "25" })] } }) : answered(""));
  put(<LookAt place={place} />);
  expect(await screen.findByText(/more may be broken than stands here/)).toBeTruthy();
  expect(screen.queryByText(/^Nothing\./)).toBeNull();
});

test("holdings that could not be read are not told as none, and nobody is asked to save them again", () => {
  put(<LookAt place={{ ...place, portfolio: "", lost: "the database does not answer" }} />);
  expect(screen.getByRole("alert").textContent).toContain("could not be read. The database does not answer.");
  expect(screen.queryByRole("link", { name: "Save a portfolio" })).toBeNull();
});

const answer = (tables: object[], more: object = {}) => ({ status: "ok", market: "IN", headline: "", facts: [], charts: [], data: {}, tables, ...more }) as unknown as Answer;
const run = {} as Run;

test("dollars stay dollars, and a portfolio of the other market is not left out", async () => {
  const today = (unit: string, name: string, value: number) => ({ ...table("Your portfolios today", ["Portfolio", "Value", "Change since the close before", "Limits broken"], [name, value, -5, 0]), units: ["", unit, unit, ""] });
  const held = answer([today("INR", "Home", 123456), today("USD", "New York", 10000)]);
  const { container } = put(<Worth answer={held} run={run} place={{ ...place, portfolio: "New York" }} />);
  await waitFor(() => expect(container.querySelector(".figure")!.textContent).toBe("$10,000.00"));
  expect(container.textContent).toContain("\u2212$5.00 since the close before");
  expect(container.textContent).toContain("Home ₹1,23,456");
});

test("the moves of another portfolio are never shown as those of this one", () => {
  put(<Moves answer={answer([table("Largest moves", ["Portfolio", "Symbol", "Move", "Day"], ["Other", "ITC", 3, "2026-12-24"])])} run={run} place={place} />);
  expect(screen.getByText(/None of them is in Main/)).toBeTruthy();
});

test("a job that ended without an answer is not done", async () => {
  const job = (name: string, run_id: string) => ({ name, title: name, capability: "a.b", at: "09:00:00", earliest: "", is_on: true, days: [{ name, day: "2026-12-24", status: "started", is_late: false, run_id, run_status: "done" }] });
  world.pages["/api/schedules"] = { schedules: [job("Drift", "a"), job("Brief", "b"), job("Old", "c")] };
  world.recent = [{ id: "a", has_answer: false }, { id: "b", has_answer: true }] as RunLine[];
  put(<RanByItself />);
  await waitFor(() => expect(screen.getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("cell")[1]!.textContent)).toEqual(["No answer", "Done", "Ran"]));
});

// ---------- Limits ----------

test("a limit that is not known for certain is said as its two ends, never as kept", () => {
  const answer = { data: { limits: [limit("a: at most 20%", "ok", "3"), limit("b: at most 20%", "not verified", "10", { worst: "25" }), limit("c: at most 20%", "broken", "21")] } } as unknown as Answer;
  const [broken, unsure, ok] = limitsOf(answer);
  expect([broken!.status, unsure!.status, ok!.status]).toEqual(["broken", "not verified", "ok"]);
  expect(standing(unsure!)).toBe("Between 10% and 25%");
  expect(standing({ ...unsure!, known: null, why: "no sector is known" })).toBe("No sector is known");
});

test("a mark that is not the person's own is outside or inside, never broken", () => {
  const limits = limitsOf({ data: { limits: [limit("a: at most 20%", "broken", "21")] } } as unknown as Answer);
  const { unmount } = put(<Limits limits={limits} own={false} />);
  expect(screen.getByText("Outside").className).toContain("doubt");
  expect(screen.queryByText("Broken")).toBeNull();
  unmount();
  put(<Limits limits={limits} own />);
  expect(screen.getByText("Broken").className).toContain("loss");
});

// ---------- Portfolios ----------

const Which = () => {
  const p = usePortfolios(true);
  return <p>{p.reading ? "reading" : `${p.name}: ${p.held.join(" ")}`}</p>;
};

test("the chosen portfolio stays in this tab, and one that is gone gives way to the first", async () => {
  known("portfolio.list", "portfolio.health");
  world.work = (id, given) => id === "portfolio.list"
    ? answered("", { tables: [table("Saved portfolios", ["Name"], ["Long"], ["Short"])] })
    : answered("", { tables: [table("Holdings", ["Symbol", "Kind"], [given.portfolio === "Long" ? "ITC" : "LT", "share"], ["PPF", "other"])] });
  put(<Which />);
  expect(await screen.findByText("Long: ITC")).toBeTruthy();
  choose("Short");
  expect(await screen.findByText("Short: LT")).toBeTruthy();
  expect(location.href).not.toContain("Short");
  choose("Gone");
  expect(await screen.findByText("Long: ITC")).toBeTruthy();
});

test("having no portfolio is no fault, and one that cannot be read is not none", async () => {
  known("portfolio.list", "portfolio.health", "report.daily");
  const refused = (code: string) => ({ status: "done", state: "No answer", reason: "words", result: { ...answered("").result, status: "not_evaluable", reason_code: code, payload: null } }) as unknown as Partial<Run>;
  const Said = () => { const p = usePortfolios(true); return <p>{p.reading ? "reading" : `lost: ${p.lost}.`}</p>; };
  world.work = () => refused("no_portfolio");
  const { unmount } = put(<Said />);
  expect(await screen.findByText("lost: .")).toBeTruthy();
  unmount();
  world.recent = []; world.runs.clear(); localStorage.clear();
  world.work = () => refused("vault_locked");
  put(<Said />);
  expect(await screen.findByText("lost: words.")).toBeTruthy();
});

test("a plan is not something a person owns: it stands only where plans may stand", async () => {
  known("portfolio.list", "portfolio.health", "report.daily");
  world.work = (id) => id === "portfolio.list" ? answered("", { tables: [table("Saved portfolios", ["Name"], ["Balanced"], ["Mine"])] })
    : id === "report.daily" ? answered("", { tables: [table("Your portfolios today", ["Portfolio"], ["Mine"])] })
    : answered("", { tables: [table("Holdings", ["Symbol", "Kind"], ["ITC", "share"])] });
  const Both = () => <><Which /><p>{usePortfolios(true, true).names.join(", ")}</p></>;
  put(<Both />);
  expect(await screen.findByText("Mine: ITC")).toBeTruthy();
  expect(screen.getByText("Mine, Balanced")).toBeTruthy();
  expect(world.started.some((s) => s.given.portfolio === "Balanced")).toBe(false);
  // What stays in the browser does not tell the name.
  choose("Mine");
  expect(JSON.stringify({ ...sessionStorage })).not.toContain("Mine");
});

test("a day is a day and no share, also in a column that can hold the name of one", () => {
  put(<Glance table={table("Where each stands", ["Figure", "Unit", "For"], ["Inflation", "%", "2026-11-30"], ["Rupees for a dollar", "INR", "2026-12-24"], ["A sector", "%", "INFY"])} />);
  expect(screen.getByText("30 Nov 2026")).toBeTruthy();
  expect(screen.getByText("₹")).toBeTruthy();
  expect(screen.getAllByRole("link").map((l) => l.getAttribute("href"))).toEqual(["/app/research/share/INFY"]);
});

// ---------- A share ----------

const DAYS = ["2026-12-24", "2026-12-23", "2026-12-21"];
const prices = {
  market: "IN", as_of: "2026-12-24", status: "ok", tables: [{ ...table("Every day, newest first", ["Day", "Open", "High", "Low", "Close", "Volume"], ...DAYS.map((d, n) => [d, 10 + n, 12, 9, 11, 100])), units: ["", "INR", "INR", "INR", "INR", ""] }],
} as unknown as Answer;
const idea = (more: Partial<Idea> = {}): Idea => ({
  id: "1", symbol: "ITC", market: "IN", kind: "breakout", status: "active", statement: "", short: false, bought: 100, quantity: 100, average_entry: "10.5",
  planned_entry: "10", stop: "9", target: "15", opened_on: "2026-12-22", closed_on: null, close_reason: null, next_review: null, about: { reasons: [], wrong_if: [] }, ...more,
});

test("the chart runs from old to new and holds what is mine: the day I bought, my stop and my target", () => {
  const chart = candles(prices, [idea()])!;
  expect(chart.x).toEqual([...DAYS].reverse());
  expect(chart.series.open).toEqual([12, 11, 10]);
  // The 22nd had no trading, so the mark stands on the 23rd.
  expect(chart.marks).toEqual([
    { x: "2026-12-23", y: "10.5", label: "bought 100", yours: true }, { y: "9", label: "your stop", yours: true }, { y: "15", label: "your target", yours: true },
  ]);
});

test("a trade in New York never stands on the page of the Indian share with the same letters", () => {
  const list = answer([table("Ideas and trades", ["Type", "Status", "Held", "Entry", "Stop", "Target", "Result", "Idea"], ["pullback", "active", 5, 20, 18, 25, 0, "1"], ["breakout", "active", 7, 1500, 1400, 1700, 0, "2"])], { data: { ideas: [idea({ market: "US" }), idea()] } });
  const { unmount } = put(<Trades answer={list} run={run} place={place} />);
  expect(screen.getAllByRole("row")).toHaveLength(2);
  expect(screen.getByText("₹1,400")).toBeTruthy();
  unmount();
  put(<Trades answer={list} run={run} place={{ ...place, url: new URLSearchParams({ market: "US" }) }} />);
  expect(screen.getByText("$18.00")).toBeTruthy();
});

test("a planned entry has its line until the share is bought, and a trade that is over leaves no levels", () => {
  expect(candles(prices, [idea({ status: "idea", opened_on: null, average_entry: null })])!.marks.map((m) => m.label)).toEqual(["your stop", "your target", "your planned entry"]);
  expect(candles(prices, [idea({ status: "closed", closed_on: "2026-12-24", close_reason: "stop" })])!.marks.map((m) => m.label)).toEqual(["bought 100", "closed: stop"]);
  // A trade before the first day of the chart is not moved into it.
  expect(candles(prices, [idea({ opened_on: "2026-01-02" })])!.marks.map((m) => m.label)).toEqual(["your stop", "your target"]);
});

test("an address can hold anything: only a symbol opens a share", () => {
  expect(symbolOf(" m&m ")).toBe("M&M");
  expect(symbolOf("bajaj-auto")).toBe("BAJAJ-AUTO");
  for (const bad of ["", "<script>", "a b", "../x", "x".repeat(41)]) expect(symbolOf(bad)).toBeNull();
});

test("only the years of the page are asked for", () => {
  const at = (years: string) => since({ ...place, url: new URLSearchParams({ years }) });
  expect(at("1")).toEqual({});
  expect(at("999")).toEqual({});
  expect(at("3").start).toBe(`${new Date().getFullYear() - 3}${at("3").start!.slice(4)}`);
});

test("a rule is a whole file with this share in it and nothing that has to be filled in", () => {
  const file = strategyFile("trend", ["M&M"]);
  expect(file).toContain('symbols: ["M&M"]');
  expect(file).toContain("id: trend-m-m\n");
  expect(strategyFile("breakout", [], "US")).toContain("index: SP500");
});

// ---------- Improve, sentences ----------

test("a change in use can be undone, one that was refused cannot", async () => {
  const change = (id: string, status: string) => ({ id, status, task: "board_meeting", verdict: "it won", at: "2026-12-20T10:00:00Z", run_id: "r", why: "", old_text: "", new_text: "" });
  world.pages["/api/improve"] = { changes: [change("a", "adopted"), change("b", "rejected")], lessons: [] };
  put(<Changes />);
  expect(await screen.findByText("In use")).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Undo this change" }));
  await waitFor(() => expect(world.pressed).toEqual([["/changes/a", ""]]));
});

test("a partial sentence marks its figures, but neither a day nor the name of an index", () => {
  const { container } = put(<p>{marked(minus("25 Dec 2026: Nifty 50 moved -0.41% to 21,813.68."), "partial")}</p>);
  expect([...container.querySelectorAll(".partial")].map((e) => e.textContent)).toEqual(["\u22120.41%", "21,813.68"]);
  expect(minus("a 21-day average, 2026-12-24 and -₹2,450")).toBe("a 21-day average, 2026-12-24 and \u2212₹2,450");
});
