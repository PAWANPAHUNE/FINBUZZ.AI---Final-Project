// The contrast of what is read and what is told apart, worked out from the tokens themselves.
import { readFileSync } from "node:fs";
import { expect, test } from "vitest";

const css = readFileSync("src/styles/tokens.css", "utf8");
const held = new Map<string, string>();
for (const [, name, value] of css.matchAll(/^\s+(--[\w-]+): ([^;]+);/gm)) if (!held.has(name!)) held.set(name!, value!);
const colour = (name: string): string => {
  const value = held.get(name) ?? "";
  return value.startsWith("var(") ? colour(value.slice(4, -1)) : value;
};
const bright = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map((n) => parseInt(hex.slice(n, n + 2), 16) / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
};
const ratio = (a: string, b: string) => {
  const [high, low] = [bright(colour(a)), bright(colour(b))].sort((x, y) => y - x);
  return (high! + 0.05) / (low! + 0.05);
};
const grounds = ["--c-land", "--c-sheet", "--c-sheet-2", "--c-sheet-3"];
const tints = ["yours", "doubt", "gain", "loss"];
const named = (start: string) => [...held.keys()].filter((n) => n.startsWith(start));
const text = [
  ...["--c-ink", "--c-ink-2", "--c-ink-3", "--c-press", "--c-silver", ...tints.map((t) => `--c-${t}`)].flatMap((f) => grounds.map((g) => [f, g])),
  ...tints.flatMap((t) => [[`--c-${t}`, `--c-${t}-tint`], ["--c-ink", `--c-${t}-tint`]]),
  ...named("--chart-heat-").map((h) => ["--c-ink", h]),
  ["--c-on-press", "--c-press"], ["--chart-text", "--chart-ground"],
] as [string, string][];
const marks = [
  ...[...named("--asset-"), ...[1, 2, 3, 4, 5, 6, 7, 8].map((n) => `--chart-${n}`), "--chart-up", "--chart-down", "--chart-volume", "--chart-yours", "--chart-event", "--chart-axis"].flatMap((m) => ["--c-land", "--c-sheet", "--c-sheet-2"].map((g) => [m, g])),
] as [string, string][];

test("every colour that a canvas or a sum reads is plain hex", () => {
  for (const name of new Set([...text, ...marks].flat())) expect(colour(name), name).toMatch(/^#[0-9a-f]{6}$/);
});
test("words reach 4.5 to 1 on every ground they stand on", () => {
  expect(text.filter(([a, b]) => ratio(a, b) < 4.5).map(([a, b]) => `${a} on ${b}: ${ratio(a, b).toFixed(2)}`)).toEqual([]);
});
test("marks of charts and holdings reach 3 to 1", () => {
  expect(marks.filter(([a, b]) => ratio(a, b) < 3).map(([a, b]) => `${a} on ${b}: ${ratio(a, b).toFixed(2)}`)).toEqual([]);
});
