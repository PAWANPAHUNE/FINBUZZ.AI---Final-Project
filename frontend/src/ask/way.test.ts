import { expect, test } from "vitest";
import { linesOf, mayBeName, wayOf } from "./way";

test.each([
  ["position size", true, "open"],
  ["tax", true, "open"],
  ["What would 100 Infosys cost me to buy and sell?", false, "ask"],
  ["Is the market rising?", true, "ask"],
  ["when does short term gain become long term", false, "ask"],
  ["Go through what I own and tell me the three things that could hurt me most", false, "agents"],
  ["compare TCS and Infosys and write down which is cheaper", false, "agents"],
  ["Read the last annual report of ITC", false, "agents"],
  ["nothing that has a name here", false, "ask"],
])("%s", (typed, opens, way) => expect(wayOf(typed, opens)).toBe(way));

const infosys = { symbol: "INFY", name: "Infosys", kind: "share", market: "IN" };
const page = (name: string) => ({ to: `/app/${name}`, name, about: "Page" });

test("a share opens by its name, and may still be asked about", () => {
  const lines = linesOf("infosys", [], [infosys]);
  expect(lines.map((l) => l.way)).toEqual(["open", "ask", "agents"]);
  expect(lines[0]).toMatchObject({ to: "/app/research/share/INFY", about: "Share, INFY" });
});
test("a page that is called so stands before a share", () => {
  expect(linesOf("tax", [page("Tax")], [{ ...infosys, name: "Taxmann" }]).map((l) => l.name).slice(0, 2)).toEqual(["Tax", "Taxmann"]);
  expect(linesOf("info", [page("Services")], [infosys])[0]!.name).toBe("Infosys");
});
test("a share of the USA keeps its market", () => {
  expect(linesOf("apple", [], [{ symbol: "AAPL", name: "Apple", kind: "share", market: "US" }])[0]).toMatchObject({ to: "/app/research/share/AAPL?market=US", about: "Share, AAPL, in the USA" });
});
test.each([["infosys", true], ["sun pharma", true], ["i", false], ["what is a bond", false], ["infosys?", false], ["compare tcs and infosys", false], ["a text of more than four words", false]])("%s may be a name: %s", (typed, may) => expect(mayBeName(typed)).toBe(may));
