import { expect, test } from "vitest";
import { answerAt, SHOWN } from "./answerAt";

const PAGES = import.meta.glob<string>("../{research,portfolio,lab}/*Page.tsx", { eager: true, query: "?raw", import: "default" });
const FEATURE = Object.entries(PAGES).filter(([, text]) => /of="\w+"/.test(text));

test("every service that has a page of its own is drawn by it, and no look of a page is missing here", () => {
  const drawn = FEATURE.flatMap(([, text]) => {
    const named = Object.fromEntries([...text.matchAll(/(\w+) = "([a-z]+\.[a-z_]+)"/g)].map((m) => [m[1]!, m[2]!]));
    return [...text.matchAll(/^\s*id: (?:"([a-z]+\.[a-z_]+)"|([A-Z]+)), name:/gm)].map((m) => m[1] ?? named[m[2]!]!);
  });
  expect(drawn.length).toBeGreaterThan(15);
  expect(drawn.sort()).toEqual(Object.keys(SHOWN).sort());
});

test("an answer stands on its own page, and only the id of its run is in the address", () => {
  expect(answerAt("goals.retire", "r1")).toBe("/app/portfolio/goals?look=goals.retire&result=r1");
  expect(answerAt("goals.plan")).toBe("/app/portfolio/goals?look=goals.plan");
  expect(answerAt("data.prices", "a b")).toBe("/app/c/data.prices?result=a%20b");
});
