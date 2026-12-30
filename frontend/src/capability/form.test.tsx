import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { ApiError } from "../api/client";
import type { Field, Form } from "../api/types";
import { GivenForm, type More } from "./GivenForm";
import { typedFrom } from "./typed";

const forms = import.meta.glob<Form>("./samples/forms/*.json", { eager: true, import: "default" });
const form = (id: string) => forms[`./samples/forms/${id}.json`]!;

const asked: string[] = [];
let reply: (path: string) => unknown = () => ({});
beforeEach(() => {
  asked.length = 0;
  vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
    asked.push(`${init?.method ?? "GET"} ${path} ${typeof init?.body === "string" ? init.body : ""}`.trim());
    return new Response(JSON.stringify(reply(path)));
  }));
});
afterEach(() => vi.unstubAllGlobals());

function show(capability: Form, more: { initial?: Record<string, string>; answer?: () => Promise<unknown> } = {}) {
  const sent: { sent: Record<string, string>; more: More }[] = [];
  const onSubmit = async (typed: Record<string, string>, about: More) => { sent.push({ sent: typed, more: about }); await more.answer?.(); };
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter><GivenForm capability={capability} onSubmit={onSubmit} {...(more.initial && { initial: more.initial })} /></MemoryRouter>
    </QueryClientProvider>,
  );
  return sent;
}
const box = (name: RegExp | string) => screen.getByRole<HTMLInputElement>("textbox", { name });
const refuse = (field: string, problem: string, doubt = false) => async () => { throw new ApiError(422, [{ field, where: field.replaceAll(".", ", "), problem }], doubt); };

test("figures are grouped while typing and sent plain, and what was saved before is there", async () => {
  const sent = show(form("risk.position_size"));
  expect(box(/^Account/).value).toBe("8,00,000");
  await userEvent.clear(box(/^Account/));
  await userEvent.type(box(/^Account/), "1500000");
  expect(box(/^Account/).value).toBe("15,00,000");
  await userEvent.type(box(/^Entry/), "1500");
  await userEvent.type(box(/^Stop/), "1425{Enter}");
  expect(sent[0]!.sent).toMatchObject({ account: "1500000", entry: "1500", stop: "1425", market: "IN", segment: "delivery" });
  expect(sent[0]!.sent).not.toHaveProperty("cash");
  expect(sent[0]!.more).toEqual({ example: false, mine: false, explain: false });
});

test("a comma of the person goes to the server as it is", async () => {
  const sent = show(form("risk.position_size"));
  await userEvent.type(box(/^Entry/), "1,5{Enter}");
  expect(sent[0]!.sent.entry).toBe("1,5");
});

test("a fault stands at its box, in the server's words, and goes when the box is changed", async () => {
  show(form("risk.position_size"), { answer: refuse("entry", "is not a number") });
  await userEvent.type(box(/^Entry/), "abc{Enter}");
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("Entry is not a number.");
  expect(box(/^Entry/).getAttribute("aria-invalid")).toBe("true");
  expect(document.getElementById(box(/^Entry/).getAttribute("aria-describedby")!.split(" ")[0]!)!.textContent).toBe("Is not a number.");
  await userEvent.click(within(alert).getByRole("link"));
  expect(document.activeElement).toBe(box(/^Entry/));
  await userEvent.type(box(/^Entry/), "1");
  expect(box(/^Entry/).getAttribute("aria-invalid")).toBeNull();
});

test("a fault under a closed fold opens it", async () => {
  show(form("risk.position_size"), { answer: refuse("broker.flat", "is not a number") });
  await userEvent.type(box(/^Entry/), "1{Enter}");
  await screen.findByRole("alert");
  const flat = document.querySelector<HTMLElement>('[id$="broker_flat"]')!;
  expect(flat.getAttribute("aria-invalid")).toBe("true");
  for (let fold = flat.closest("details"); fold; fold = fold.parentElement?.closest("details") ?? null) expect(fold.open).toBe(true);
});

const holdings = () => screen.getByRole("table", { name: "Holdings" });
const cell = (name: string) => within(holdings()).getByRole<HTMLInputElement>("textbox", { name });

test("ten holdings pasted from a spreadsheet are ten rows, and the wrong one is marked at its cell", async () => {
  const names = ["INFY", "TCS", "ITC", "LT", "SBIN", "WIPRO", "ONGC", "NTPC", "BEL", "HAL"];
  const sent = show(form("risk.exposure"), { answer: refuse("holdings.3.quantity", "is not a number") });
  fireEvent.paste(cell("Symbol, row 1"), { clipboardData: { getData: () => `Instrument\tQty.\tAvg. cost\tP&L\r\n${names.map((n, k) => `${n}\t${k === 3 ? "ten" : 10 + k}\t1,400\t5`).join("\r\n")}\r\n` } });
  expect(within(holdings()).getAllByRole("rowheader")).toHaveLength(10);
  expect(cell("Symbol, row 10").value).toBe("HAL");
  expect(screen.getByText(/10 rows pasted/).textContent).toContain("not taken, because no column fits: P&L");
  await userEvent.click(screen.getByRole("button", { name: "Work it out" }));
  expect(sent[0]!.sent.holdings!.split("\n")).toHaveLength(11);
  expect(sent[0]!.sent.holdings).toContain("| INFY | 10 | 1400 |");
  await waitFor(() => expect(cell("Quantity, row 4").getAttribute("aria-invalid")).toBe("true"));
  expect(within(holdings()).getAllByText("is not a number")).toHaveLength(1);
  await userEvent.click(within(screen.getByRole("alert")).getByRole("link"));
  expect(document.activeElement).toBe(cell("Quantity, row 4"));
  await userEvent.click(screen.getByRole("button", { name: "Undo" }));
  expect(cell("Symbol, row 1").value).toBe("");
});

test("an empty row between two does not move the fault to the wrong row", async () => {
  show(form("risk.exposure"), { answer: refuse("holdings.1.quantity", "is not a number") });
  await userEvent.type(cell("Symbol, row 1"), "INFY");
  await userEvent.type(cell("Symbol, row 3"), "TCS");
  await userEvent.type(cell("Quantity, row 3"), "x");
  await userEvent.click(screen.getByRole("button", { name: "Work it out" }));
  await waitFor(() => expect(cell("Quantity, row 3").getAttribute("aria-invalid")).toBe("true"));
  // The server counts two rows, the person sees three.
  expect(screen.getByRole("alert").textContent).not.toContain("row 2");
});

test("a pasted column keeps its empty places, and an empty cell empties", async () => {
  show(form("risk.exposure"));
  for (const [n, name] of ["INFY", "TCS", "ITC"].entries()) await userEvent.type(cell(`Symbol, row ${n + 1}`), name);
  await userEvent.type(cell("Price, row 2"), "99");
  fireEvent.paste(cell("Price, row 1"), { clipboardData: { getData: () => "1400\n\n450\n" } });
  expect([1, 2, 3].map((n) => cell(`Price, row ${n}`).value)).toEqual(["1400", "", "450"]);
  expect([1, 2, 3].map((n) => cell(`Symbol, row ${n}`).value)).toEqual(["INFY", "TCS", "ITC"]);
});

test("Enter goes down a row and makes one at the end", async () => {
  show(form("risk.exposure"));
  await userEvent.type(cell("Symbol, row 3"), "ITC{Enter}");
  await waitFor(() => expect(document.activeElement).toBe(cell("Symbol, row 4")));
});

test("the example is asked for, named, and gives the person's own values back", async () => {
  reply = () => form("risk.exposure.example");
  const sent = show(form("risk.exposure"));
  await userEvent.type(cell("Symbol, row 1"), "MINE");
  await userEvent.click(screen.getByRole("button", { name: "Fill in the example" }));
  expect(await screen.findByText("This is an example.")).toBeTruthy();
  expect(cell("Symbol, row 1").value).toBe("INFY");
  await userEvent.click(screen.getByRole("button", { name: "Work it out" }));
  expect(sent[0]!.more.example).toBe(true);
  // A second round, with a box of the example changed, must not make the example the person's own.
  for (let round = 0; round < 2; round++) {
    await userEvent.type(cell("Symbol, row 1"), "X");
    await userEvent.click(screen.getByRole("button", { name: "Take the example away" }));
    expect(cell("Symbol, row 1").value).toBe("MINE");
    expect(screen.queryByText("This is an example.")).toBeNull();
    const again = screen.getByRole("button", { name: "Fill in the example" });
    expect(document.activeElement).toBe(again);
    await userEvent.click(again);
    await screen.findByText("This is an example.");
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Take the example away" }));
  }
});

test("a service that writes shows every value and asks once; a change asks anew", async () => {
  const sent = show(form("journal.new_idea"));
  await userEvent.type(box(/^Symbol/), "INFY");
  await userEvent.type(box(/^Statement/), "It rose");
  await userEvent.click(screen.getByRole("button", { name: "Look over what changes" }));
  expect(sent).toHaveLength(0);
  const look = screen.getByRole("region", { name: form("journal.new_idea").title });
  expect(look.textContent).toContain("INFY");
  expect(look.textContent).toContain("It rose");
  await userEvent.type(box(/^Statement/), " twice");
  expect(screen.queryByRole("button", { name: "Yes, do exactly this" })).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Look over what changes" }));
  await userEvent.click(screen.getByRole("button", { name: "Yes, do exactly this" }));
  expect(sent).toHaveLength(1);
  expect(sent[0]!.sent.statement).toBe("It rose twice");
});

test("when it is doubtful whose values they are, the tick appears and is sent", async () => {
  const sent = show({ ...form("risk.position_size"), writes: false }, { answer: refuse("", "These boxes still hold the example", true) });
  await userEvent.type(box(/^Entry/), "5{Enter}");
  await userEvent.click(await screen.findByRole("checkbox", { name: /They are mine/ }));
  await userEvent.click(screen.getByRole("button", { name: "Work it out" }));
  expect(sent[1]!.more.mine).toBe(true);
});

test("a share is found by its name, and its market goes along", async () => {
  const found = [{ symbol: "INFY", name: "Infosys Limited", market: "IN", kind: "share" }, { symbol: "INFY", name: "Infosys Limited", market: "US", kind: "share" }];
  reply = (path) => path.endsWith("/runs") ? { id: "r1" } : { status: "done", state: "Done", reason: "", result: { status: "ok", payload: { headline: "", data: { found } }, sources: [] } };
  const sent = show(form("risk.position_size"));
  await userEvent.click(screen.getByText(/^More choices/));
  await userEvent.type(box(/^Symbol/), "infosys");
  await userEvent.click(screen.getByRole("button", { name: "Find" }));
  expect(asked[0]).toBe('POST /api/capabilities/data.find/runs {"given":{"text":"infosys"}}');
  await userEvent.click(await screen.findByRole("button", { name: /INFY.*US/ }));
  expect(box(/^Symbol/).value).toBe("INFY");
  await userEvent.type(box(/^Entry/), "5{Enter}");
  expect(sent[0]!.sent).toMatchObject({ symbol: "INFY", market: "US" });
});

test("a figure with a unit of the server shows it; a fault marks its line in a text for programs; a new kind is named", async () => {
  const base = form("risk.position_size").fields.find((f) => f.name === "entry")!;
  const field = (name: string, more: object): Field => ({ ...base, name, path: name, label: name, must: false, ...more }) as Field;
  const capability = { ...form("risk.position_size"), fields: [field("money", { unit: "INR" }), field("part", { unit: "%" }), field("rules", { widget: "yaml", start: "a: 1\nb: [" }), field("odd", { widget: "star" })] };
  show(capability, { answer: refuse("rules", "line 2, column 4: this list is not closed") });
  expect(box(/^money/).parentElement!.textContent).toBe("₹");
  expect(box(/^part/).parentElement!.textContent).toBe("%");
  expect(document.querySelector("[data-unknown-kind=star]")).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Work it out" }));
  await waitFor(() => expect(document.querySelector("pre span[class*=wrongLine]")?.textContent?.trim()).toBe("2"));
});

test("the values of a saved run stand in the boxes again", () => {
  const { fields } = form("risk.check_trade");
  const typed = typedFrom(fields, { orders: [{ symbol: "INFY", entry: "1500", in_plan: true, rules: [{ rule: "no-averaging-down", answer: "followed" }] }], broker: { flat: "20" }, only_in_journal: true, held_elsewhere: [{ symbol: "TCS", quantity: "5", average_cost: "3000" }] });
  expect(typed).toMatchObject({ "orders.0.symbol": "INFY", "orders.0.in_plan": "on", "orders.0.rules.no-averaging-down.answer": "followed", "orders.1.symbol": "", "broker.flat": "20", only_in_journal: "true" });
  expect(typed.held_elsewhere).toContain("| TCS | 5 | 3000 |");
});

test("what was taken away is a decision too, and is looked over", async () => {
  const asked = form("journal.new_idea");
  const usual = asked.fields.map((f) => (f.name === "short" ? { ...f, start: true, usual: true } : f));
  const sent = show({ ...asked, fields: usual } as never);
  await userEvent.type(box(/^Symbol/), "INFY");
  await userEvent.click(screen.getByRole("checkbox", { name: "Short" }));
  await userEvent.clear(box(/^Review every/));
  await userEvent.click(screen.getByRole("button", { name: "Look over what changes" }));
  const look = screen.getByRole("region", { name: asked.title });
  expect(within(look).getByText("Short").nextElementSibling!.textContent).toBe("No");
  expect(within(look).getByText("Review every").nextElementSibling!.textContent).toBe("empty, so 30 counts");
  await userEvent.click(screen.getByRole("button", { name: "Change something" }));
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Look over what changes" }));
  expect(sent).toHaveLength(0);
});
