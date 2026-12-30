import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import type { SourceRef } from "../api/types";
import { readOf, SOURCES, sourceName } from "./sources";

const yaml = readFileSync("../src/finbuzz/data/sources.yaml", "utf8");
const ids = [...yaml.matchAll(/^([a-z_0-9]+):\n {2}title: /gm)].map((m) => m[1]!);

describe("the names of the sources", () => {
  it("has a name for people for every source of Finbuzz", () => {
    expect(ids.length).toBeGreaterThan(20);
    expect(ids.filter((id) => !SOURCES[id])).toEqual([]);
    expect(Object.values(SOURCES).filter((n) => n.includes("_"))).toEqual([]);
  });

  it("calls nse_files by its name for people", () => {
    expect([sourceName("nse_files"), sourceName("you"), sourceName("Something else")]).toEqual(["NSE (stock exchange)", "You", "Something else"]);
  });

  it("says what was read without a code name, one line for each kind", () => {
    const of = (provider: string, dataset: string, day = "2026-12-29") => ({ provider, dataset, retrieved_at: day }) as SourceRef;
    const read = readOf([
      of("yahoo", "instrument:INFY (with nse_files)"), of("nse_files", "members:NIFTYAUTO (with yahoo)"), of("yahoo", "prices:INFY"), of("yahoo", "prices:ITC", "2026-12-24"),
      of("rulebook", "stt.delivery.buy"), of("rulebook", "tax.cess"), of("you", "your trade journal"), of("yahoo", "prices of 13 shares (with nse_files)"),
    ]);
    expect(read.map((r) => `${r.name}: ${r.what}`)).toEqual([
      "Yahoo Finance: name and kind of INFY", "NSE (stock exchange): members of NIFTYAUTO", "Yahoo Finance: prices of 2 shares", "Finbuzz's rule book: 2 rules",
      "You: your trade journal", "Yahoo Finance: prices of 13 shares",
    ]);
    expect(read[2]!.at).toBe("2026-12-24");
    expect(read.map((r) => r.what).join(" ")).not.toMatch(/_|\.\w|:/);
  });
});
