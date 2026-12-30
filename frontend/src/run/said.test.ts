import { expect, test } from "vitest";
import cases from "./said.cases.json";
import { saidOf } from "./said";

test.each(cases.map((c, n) => [n, c] as const))("case %i reads as the server writes it on the old page", (_, { given, said }) => {
  expect(saidOf(given)).toEqual(said);
});

test("a sign that hides or turns the text is visible", () => {
  expect(JSON.stringify(saidOf({ text: "a\u202eb\u00a0c\u200b" }))).toContain("a[U+202E]b[U+00A0]c[U+200B]");
});
