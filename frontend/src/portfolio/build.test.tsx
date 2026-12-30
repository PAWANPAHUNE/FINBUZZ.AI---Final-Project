import { render } from "@testing-library/react";
import { expect, test } from "vitest";
import type { Field } from "../api/types";
import { rowsText } from "../capability/typed";
import { put } from "../workspaces/world";
import { Sentence, type Told } from "../page/Sentence";
import { LimitWords } from "./limitWords";
import type { Featured } from "../page/useFeature";

const columns = ["what", "name", "least", "most"].map((name) => ({ name, label: name, widget: "text" })) as unknown as Field[];
const form = { title: "Build", off: "", fields: [{ name: "limits", path: "limits", label: "Limits", widget: "rows", columns }] } as unknown as Featured["form"];
function said(...rows: string[][]) {
  const sent = { limits: rowsText(rows, columns) }, filling = { typed: sent, put: () => {}, faults: () => [], id: "t" } as unknown as Told["filling"];
  const { container } = put(<Sentence of={{ form, filling, go: () => {}, doing: "rests", error: null, doubt: false, example: false } as unknown as Told} button="Go" works="…">keep <LimitWords form={form} sent={sent} />.</Sentence>);
  const words = container.querySelector("p")!;
  // What stands in a box counts as said.
  for (const box of words.querySelectorAll("input")) box.replaceWith(box.value || box.placeholder);
  return words.textContent;
}

test("a limit for every share says so and leaves no empty place", () => {
  expect(said(["one_holding", "", "", "20"], ["one_sector", "", "", "35"])).toMatch(/^keep every share at most 20.*% and every sector at most 35.*%\.$/);
});

test("a group keeps its name, a floor is a floor, a number of shares has no percent sign", () => {
  expect(said(["group", "IT", "10", ""])).toMatch(/^keep IT.* at least 10.*%\.$/);
  expect(said(["number_of_holdings", "", "", "12"])).toMatch(/^keep the number of shares at most 12[^%]*\.$/);
  expect(said()).toBe("keep its saved limits.");
});

test("both ends of a limit are said, and what does not fit into the sentence is counted", () => {
  expect(said(["number_of_holdings", "", "15", "30"])).toBe("keep the number of shares at least 15 and at most 30.");
  expect(said(["one_holding", "", "", "20"], ["one_sector", "", "", "35"], ["group", "IT", "", "10"])).toMatch(/, and 1 more under “Set more”\.$/);
});

test("a box that is emptied keeps its meaning: at most never turns into at least", () => {
  const row = (most: string) => ({ limits: rowsText([["group", "banks", "", most]], columns) });
  const page = (most: string) => {
    const sent = row(most), filling = { typed: sent, put: () => {}, faults: () => [], id: "t" } as unknown as Told["filling"];
    return <Sentence of={{ form, filling, go: () => {}, doing: "rests", error: null, doubt: false, example: false } as unknown as Told} button="Go" works="…">keep <LimitWords form={form} sent={sent} />.</Sentence>;
  };
  const { container, rerender } = render(page("20"));
  rerender(page(""));
  expect(container.textContent).toContain("at most");
  expect(container.textContent).not.toContain("at least");
});
