import { expect, test } from "vitest";
import { papers } from "./DocWords";

test("documents come first, the tables of a run are left out, what is chosen always stays", () => {
  const files = ["rules-orders-a602c0d2.csv", "holdings-20261230.csv", "report.pdf"].map((name, n) => ({ id: `${n}`, name, made: n === 0 }));
  expect(papers(files, "").map((f) => f.name)).toEqual(["report.pdf", "holdings-20261230.csv"]);
  expect(papers(files, "0")).toHaveLength(3);
});
