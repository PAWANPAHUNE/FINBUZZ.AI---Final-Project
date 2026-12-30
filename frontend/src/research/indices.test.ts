import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { LISTS } from "./indices";

describe("the lists one can look through", () => {
  it("are those of the server, under the same names", () => {
    const server = readFileSync("../src/finbuzz/data/symbols.py", "utf8");
    for (const [key, name] of Object.entries(LISTS)) expect(server).toContain(`"${key}": ("${name}"`);
  });
});
