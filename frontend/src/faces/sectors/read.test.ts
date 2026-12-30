import { describe, expect, it } from "vitest";
import type { Answer } from "../../api/types";
import flows from "../samples/sectors__sectors.flows.json";
import rotation from "../samples/sectors__sectors.rotation.json";
import themes from "../samples/sectors__sectors.themes.json";
import { moved, readSectors, saysOf, verdict } from "./read";

const words = (s: string) => s.split(/\s+/).length;

const answer = (s: { result: { payload: unknown; status: string; as_of: string } }) =>
  ({ ...(s.result.payload as object), status: s.result.status, as_of: s.result.as_of }) as Answer;
const main = answer(rotation);
const all = { "sectors.rotation": main, "sectors.flows": answer(flows), "sectors.themes": answer(themes) };
/** The same answer with other figures in one row of the table. */
const changed = (name: string, column: string, value: number | null): Answer => ({
  ...main,
  tables: main.tables.map((t) => ({
    ...t, rows: t.rows.map((r) => (r[0] === name ? r.map((c, i) => (t.columns[i] === column ? value : c)) : r)),
  })),
});

describe("the sectors against the Nifty 50", () => {
  const view = readSectors(main, all);

  it("lists ten sectors, strongest first, with the answer's own figures", () => {
    expect(view.day).toBe("24 Dec 2026");
    expect(view.sectors).toHaveLength(10);
    expect(view.sectors[0]).toMatchObject({ name: "Pharma", ahead: "+8.61%" });
    expect(view.sectors[0]!.spans["3 months"]).toMatchObject({ shown: "+17%", apart: 8.61 });
    expect(view.nifty["3 months"].shown).toBe("+8.40%");
    expect(view.sectors.map((s) => s.name)).not.toContain("50, to compare");
  });

  it("names who leads and who has fallen furthest behind from the facts", () => {
    expect(view.leads).toBe("Pharma");
    expect(view.behind).toBe("Metal");
  });

  it("calls a sector coming only when it was behind for three months and is ahead for a month and a week", () => {
    // Metal beat the Nifty 50 over the month but not over the week.
    expect(view.coming).toEqual(["Energy"]);
    expect(view.fading).toEqual([]);
  });

  it("says that none is coming when none is", () => {
    expect(readSectors(changed("Nifty Energy", "1 week", -3)).coming).toEqual([]);
  });

  it("does not draw a missing move as zero", () => {
    const gap = readSectors(changed("Nifty Energy", "1 month", null));
    const energy = gap.sectors.find((s) => s.name === "Energy")!;
    expect(energy.spans["1 month"]).toMatchObject({ apart: null, shown: "not known" });
    expect(gap.coming).toEqual([]);
  });

  it("knows the strongest and the weakest of every span", () => {
    expect(view.ends["1 month"]).toEqual({ first: "Pharma", last: "FMCG" });
    expect(view.ends["1 week"]).toEqual({ first: "Pharma", last: "Realty" });
  });

  it("names the sector that could not be ranked, and the share of members only when it is known", () => {
    expect(view.unranked).toEqual(["Media"]);
    expect(view.sectors[0]!.rising).toBe("not known");
    expect(view.sectors.find((s) => s.name === "Bank")!.rising).toBe("0%");
  });
});

describe("the verdict", () => {
  const view = readSectors(main, all);
  it("says who leads, who falls behind and who beats the market lately, though it may still be falling, in at most 14 words", () => {
    expect(verdict(view, "3 months")).toBe("Pharma leads, Metal falls behind, Energy beats the market lately.");
    expect(words(verdict(view, "3 months"))).toBeLessThanOrEqual(14);
  });
  it("does not promise a return that is not there", () => {
    expect(verdict(readSectors(changed("Nifty Energy", "1 week", -3)), "3 months")).toBe("Pharma leads, Metal falls behind, and no other has turned.");
  });
  it("speaks of the ends only for another span", () => {
    expect(verdict(view, "1 month")).toBe("Over one month Pharma leads, FMCG falls behind.");
  });
  it("stands beside the move of the one that leads, or of the one that was pressed", () => {
    expect(saysOf(view, "3 months", "")).toMatchObject({ figure: "+17%", under: "Pharma, over three months" });
    expect(saysOf(view, "3 months", "Metal")).toEqual({ figure: "−12.20%", under: "Metal, over three months", verdict: "Metal lost 12.20%, worse than the market." });
  });
  it("tells a move with a word and no sign", () => {
    expect([moved(-4.4), moved("17.0"), moved(0), moved(null)]).toEqual(["lost 4.40%", "gained 17%", "did not move", "moved by an amount that is not known"]);
  });
});

describe("money and themes beside it", () => {
  it("tells what foreign funds did, with the day of the report", () => {
    expect(readSectors(main, all).funds).toMatchObject({ last: "₹428.45 crore", month: "₹30,393.89 crore", bought: true, monthBought: true, day: "24 Dec 2026" });
  });

  it("puts rising and falling themes apart", () => {
    const { themes: found } = readSectors(main, all);
    expect(found!.rising[0]).toEqual({ name: "Exchanges and brokers", shown: "+10.70%" });
    expect(found!.falling[0]).toEqual({ name: "Clean energy", shown: "−15.70%" });
    expect(found!.rising).toHaveLength(4);
  });

  it("leaves them out when their answers are not there", () => {
    expect(readSectors(main)).toMatchObject({ funds: null, themes: null });
  });
});

it("has no sectors for an answer without the table", () => {
  expect(readSectors({ ...main, tables: [], facts: [] }).sectors).toEqual([]);
});
