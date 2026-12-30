import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Answer, Run } from "../api/types";
import { answerOf } from "../lib/answer";
import { figure } from "../lib/figures";
import { AnswerView } from "./AnswerView";
import { isNumber } from "./words";

const samples = import.meta.glob<Run>("./samples/*.json", { eager: true, import: "default" });
const sample = (name: string) => samples[`./samples/${name}.json`]!;

beforeEach(() => { vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ files: [], services: [] })))); });
afterEach(() => vi.unstubAllGlobals());

function show(answer: Answer, madeUp = false) {
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={queries}><MemoryRouter><AnswerView answer={answer} madeUp={madeUp} /></MemoryRouter></QueryClientProvider>);
}

const blank = (more: Partial<Answer>): Answer => ({ ...answerOf(sample("writes"))!, facts: [], tables: [], charts: [], notes: [], files: [], sources: [], ...more });

test.each(Object.keys(samples).filter((n) => answerOf(samples[n]!)))("%s: every fact, column, note and list is on the page", (name) => {
  const answer = answerOf(samples[name]!)!;
  show(answer);
  const page = document.body.textContent!.replaceAll("\u00a0", " ");
  for (const f of answer.facts) {
    expect(page).toContain(f.label);
    if (f.how) expect(page).toContain(f.how);
    if (isNumber(f.value)) expect(page).toContain(figure(f.value, f.unit));
  }
  for (const n of answer.notes) expect(page).toContain(n);
  for (const t of answer.tables) {
    expect(page).toContain(t.title);
    if (!t.rows.length) continue;
    if (t.columns.length === 1) {
      // One column of sentences is a list of sentences.
      for (const [v] of t.rows) expect(screen.getAllByRole("listitem").some((li) => li.textContent === v)).toBe(true);
      continue;
    }
    const table = screen.getAllByRole("table", { name: t.title }).find((x) => within(x).queryAllByRole("row").length === t.rows.length + 1);
    expect(table, t.title).toBeTruthy();
    expect(within(table!).getAllByRole("columnheader")).toHaveLength(t.columns.length);
    // Every figure of every cell, in its own row and column. A change has a + besides.
    const lines = within(table!).getAllByRole("row").slice(1);
    t.rows.forEach((r, n) => r.forEach((v, k) => {
      const cell = lines[n]!.children[k]!.textContent!;
      if (isNumber(v)) expect(cell.replace(/^\+/, ""), `${t.title}, row ${n + 1}, ${t.columns[k]}`).toBe(figure(v, t.units[k]));
      else if (v !== null && v !== "") expect(cell.length, `${t.title}, row ${n + 1}, ${t.columns[k]}`).toBeGreaterThan(0);
    }));
  }
  expect(document.querySelector("[style]")).toBeNull();
});

test("a partial answer says so, why, and marks its figures", () => {
  show(answerOf(sample("position-size"))!);
  expect(screen.getByText("This answer is partial.").parentElement!.textContent).toContain("Charges missing.");
  const heading = screen.getByRole("heading", { level: 2, name: "Buy at most 63 shares; the limit is your risk." });
  expect(within(heading).getByText("63").className).toBe("partial");
  // What is missing stands before the tables.
  const order = screen.getAllByRole("heading").map((h) => h.textContent);
  expect(order.indexOf("Good to know")).toBeLessThan(order.indexOf("What each rule allows"));
});

test("a kind of holding has its word and its colour, any other kind stays as it is", () => {
  show(blank({ tables: [{ title: "Holdings", columns: ["Symbol", "Kind"], rows: [["GOLDBEES", "etf"], ["SGB", "gold_bond"], ["X", "swing"]], units: ["", ""], told: false }] as never }));
  expect(screen.getByText("Gold bond").dataset.asset).toBe("gold_bond");
  expect(screen.getByText("Traded fund").className).toBe("asset");
  expect(screen.getByText("swing").dataset.asset).toBeUndefined();
});

test("a decision in capitals is said in words, a share in capitals stays", () => {
  show(blank({ tables: [{ title: "Orders", columns: ["Name", "Decision"], rows: [["TATA STEEL", "REVIEW REQUIRED"]], units: ["", ""], told: false }] as never }));
  expect(screen.getByText("Review required")).toBeTruthy();
  expect(screen.getByText("TATA STEEL")).toBeTruthy();
});

test("an old answer says so", () => {
  show(blank({ status: "stale", reason_code: "old_prices" }));
  expect(screen.getByText("This answer rests on old figures.").parentElement!.textContent).toContain("Old prices.");
});

test("a change has its sign, an amount has none, and what is missing is not known", () => {
  show(blank({ facts: [
    { label: "Gain on paper", value: "5935.5", unit: "INR", how: "" }, { label: "Value", value: 100, unit: "INR", how: "" },
    { label: "Result", value: -20.5, unit: "%", how: "" }, { label: "Largest", value: null, unit: "%", how: "" },
  ] }));
  expect(screen.getByText("+₹5,935.50").className).toBe("gain");
  expect(screen.getByText("₹100")).toBeTruthy();
  expect(screen.getByText("\u221220.50%").className).toBe("loss");
  expect(screen.getByText("not known").className).toBe("unknown");
});

test("made-up data, opinions, words without proof and an unexamined model are named", () => {
  show(blank({ output_class: "security_opinion", text: "It **rose**.", model: "groq/x", removed: 2, qualified: false, text_note: "The model did not see your figures" }), true);
  for (const said of [/Made-up data/, /a model's opinion/, /2 numbers had no proof and were taken out/, /has not passed the exam/, /did not see your figures/]) {
    expect(screen.getAllByText(said).length).toBeGreaterThan(0);
  }
});

test("an opinion without a text is not called a model's", () => {
  show(blank({ output_class: "security_opinion" }));
  expect(screen.getByText("This is an opinion for your own use.")).toBeTruthy();
});

test("what was kept back is said with its reason", () => {
  show(blank({ text: "", text_note: "The explanation was held back: it read like advice" }));
  expect(screen.getByText(/held back: it read like advice/)).toBeTruthy();
});

const list = (rows: Answer["tables"][number]["rows"], more = {}): Answer =>
  blank({ tables: [{ title: "List", columns: ["Symbol", "Value"], units: ["", "INR"], told: false, rows, ...more }] });
const column = () => within(screen.getByRole("table", { name: "List" })).getAllByRole("row").slice(1).map((r) => r.textContent);

test("sorting: figures by size, not known at the end both ways, the third press gives the order back", async () => {
  show(list([["B", "9"], ["C", null], ["A", "100"], ["D", "20.5"]]));
  const head = screen.getByRole("columnheader", { name: "Value" });
  const press = () => userEvent.click(within(head).getByRole("button"));
  await press();
  expect(head.getAttribute("aria-sort")).toBe("descending");
  expect(column()).toEqual(["A₹100", "D₹20.50", "B₹9", "Cnot known"]);
  await press();
  expect(column()).toEqual(["B₹9", "D₹20.50", "A₹100", "Cnot known"]);
  await press();
  expect(head.getAttribute("aria-sort")).toBeNull();
  expect(column()).toEqual(["B₹9", "Cnot known", "A₹100", "D₹20.50"]);
});

test("the figures are copied for a spreadsheet, in the order on the page", async () => {
  const user = userEvent.setup();
  show(list([["B", "9"], ["A", "123456.789"]]));
  await user.click(screen.getByRole("button", { name: "Symbol" }));
  await user.click(screen.getByRole("button", { name: "Copy figures" }));
  expect(await navigator.clipboard.readText()).toBe("Symbol\tValue (INR)\nA\t123456.79\nB\t9");
  expect(screen.getByRole("button", { name: "Copied" })).toBeTruthy();
});

test("2,500 rows: only those in sight are in the page, and all are counted, sorted and found", async () => {
  show(list(Array.from({ length: 2500 }, (_, n) => [`S${n}`, n])));
  const table = screen.getByRole("table", { name: "List" });
  expect(within(table).getAllByRole("row").length).toBeLessThan(80);
  expect(table.getAttribute("aria-rowcount")).toBe("2501");
  await userEvent.click(within(table).getByRole("button", { name: "Value" }));
  expect(within(table).getAllByRole("row")[1]!.textContent).toBe("S2499₹2,499");
  await userEvent.type(screen.getByRole("searchbox"), "S77");
  expect(screen.getByRole("status").textContent).toBe("11 of 2,500");
  expect(within(table).getAllByRole("row")).toHaveLength(12);
});

test("a symbol leads to its prices in its own market; an address outside opens beside the app", () => {
  show(list([["INFY", "US", "https://example.com/a"]], { columns: ["Symbol", "Market", "Story"], units: [] }));
  expect(screen.getByRole("link", { name: "INFY" }).getAttribute("href")).toBe("/app/c/data.prices?symbol=INFY&market=US");
  expect(screen.getByRole("link", { name: /example/ }).getAttribute("rel")).toContain("noopener");
});

test("a workflow shows each of its answers and what was left out", () => {
  const part = { ...blank({ headline: "Two found." }), title: "Look for shares", step: "a" };
  show(blank({ headline: "The week", parts: [part], left_out: ["News: no file"] }));
  expect(screen.getByRole("heading", { level: 2, name: "Look for shares" })).toBeTruthy();
  expect(screen.getByText("Two found.")).toBeTruthy();
  expect(screen.getByText("News: no file")).toBeTruthy();
});

test("an old step of a workflow says so on its own figures, and the steps beside it do not", () => {
  const part = (title: string, status: string) => ({ ...blank({ headline: `${title} is 10`, facts: [{ label: `Worth of ${title}`, value: 10, unit: "INR", how: "" }], notes: [] }), title, status, reason_code: status === "ok" ? "" : "old_prices" });
  show(blank({ status: "stale", parts: [part("First", "ok"), part("Second", "stale")] as never }));
  expect(screen.getByText("This step rests on old figures.").parentElement!.textContent).toContain("Old prices.");
  const [first, second] = screen.getAllByText("₹10");
  expect(first!.closest(".stale")).toBeNull();
  expect(second!.closest(".stale")).not.toBeNull();
});
