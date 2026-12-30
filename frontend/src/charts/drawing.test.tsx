import { fireEvent, render, screen, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { describe, expect, test, vi } from "vitest";
import type { Chart } from "../api/types";
import { figure } from "../lib/figures";
import { ChartView } from "./ChartView";
import { tone } from "./Parts";
import { pieces } from "./pieces";

// jsdom has no canvas: the charts over time are proved in the browser, in tests/charts.spec.ts.
vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));

// A drawing as wide as on a desk; jsdom lays nothing out.
Object.defineProperty(HTMLElement.prototype, "clientWidth", { configurable: true, get: () => 900 });

const sample = (name: string) => (JSON.parse(readFileSync(`src/charts/samples/${name}.json`, "utf8")) as { chart: Chart }).chart;
const widths = (root: HTMLElement, look: string) => [...root.querySelectorAll(`rect.bar${look}`)].map((r) => Number(r.getAttribute("width")));

describe("drawings in SVG", () => {
  test("bars lie down, are as long as their figures, and print them", async () => {
    const chart = sample("sectors-pie");
    const { container } = render(<ChartView chart={chart} />);
    await screen.findByText(/drawn as bars/);
    const values = chart.series.Value as number[], drawn = widths(container, "");
    expect(drawn).toHaveLength(values.length);
    const each = drawn[0]! / values[0]!;
    values.forEach((v, n) => expect(drawn[n]!).toBeCloseTo(Math.max(1, v * each), 3));
    for (const v of values) expect([...container.querySelectorAll("text.val")].some((t) => t.textContent === figure(v, "INR"))).toBe(true);
  });

  test("bars below zero go the other way and are red, with their sign", async () => {
    const { container } = render(<ChartView chart={sample("fall-bar")} />);
    await screen.findByRole("slider");
    const values = sample("fall-bar").series["Do nothing"] as number[];
    expect(container.querySelectorAll("rect.bar.neg")).toHaveLength(values.filter((v) => v < 0).length);
    expect([...container.querySelectorAll("text.val")].filter((t) => t.textContent!.startsWith("−"))).toHaveLength(values.filter((v) => v < 0).length);
    expect(container.querySelector(".is-yours .level")).not.toBeNull();
  });

  test("a pie shows each given figure and works out no share", async () => {
    const chart = sample("owned-pie");
    const { container } = render(<ChartView chart={chart} />);
    await screen.findByRole("slider");
    expect(container.querySelectorAll("path.part")).toHaveLength(chart.x.length);
    const items = within(screen.getByRole("list")).getAllByRole("listitem");
    chart.x.forEach((name, n) => expect(items[n]!.textContent).toBe(`${name}${figure(chart.series.Worth![n], "INR")}`));
    expect(container.textContent).not.toContain("%");
  });

  test("a heat table holds every figure in its cell", async () => {
    const chart = sample("returns-heat");
    render(<ChartView chart={chart} />);
    const table = await screen.findByRole("table", { name: chart.title });
    const rows = within(table).getAllByRole("row").slice(1);
    Object.entries(chart.series).forEach(([name, values], r) => {
      const [head, ...cells] = [...rows[r]!.children];
      expect(head!.textContent).toBe(name);
      values.forEach((v, n) => expect(cells[n]!.textContent).toBe(v === null ? "–not known" : figure(v)));
    });
    expect([tone(-10, 10), tone(-2, 10), tone(0, 10), tone(2, 10), tone(10, 10), tone(0, 0), tone(null, 10)]).toEqual(["l2", "l1", "z", "g1", "g2", "z", undefined]);
  });

  test("the table opens with exactly the figures, and the reading follows the keys", async () => {
    const chart = sample("ladder");
    render(<ChartView chart={chart} known="partial" />);
    const slider = await screen.findByRole("slider");
    expect(screen.getByText("Partial")).toBeTruthy();
    fireEvent.keyDown(slider, { key: "ArrowRight" });
    const said = `${figure(chart.x[1])}: Interest ${figure(chart.series.Interest![1], "INR")}, Face value ${figure(chart.series["Face value"]![1], "INR")}`;
    expect(slider.getAttribute("aria-valuetext")).toBe(said);
    expect(screen.getByText(said)).toBeTruthy();
    fireEvent.keyDown(slider, { key: "End" });
    expect(slider.getAttribute("aria-valuenow")).toBe(String(chart.x.length - 1));
  });

  test("a chart without figures says so", async () => {
    render(<ChartView chart={{ title: "Nothing", kind: "line", x: [], series: {}, unit: "", marks: [] }} />);
    expect(await screen.findByText("There are no figures to draw.")).toBeTruthy();
    expect(screen.queryByRole("slider")).toBeNull();
  });

  test("a line is cut where a figure is missing", () => {
    expect(pieces([{ n: 0 }, { n: 1 }, { n: 4 }, { n: 6 }, { n: 7 }]).map((p) => p.map((q) => q.n))).toEqual([[0, 1], [4], [6, 7]]);
  });
});
