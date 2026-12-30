import type { Answer } from "../../api/types";
import { day, figure, NOT_KNOWN } from "../../lib/figures";

const factOf = (answer: Answer | undefined, label: string) => answer?.facts?.find((f) => f.label === label);
const shownFact = (answer: Answer | undefined, label: string) => {
  const found = factOf(answer, label);
  return figure(found?.value, found?.unit);
};
const numberOf = (value: unknown): number | null =>
  value === null || value === undefined || value === "" || !Number.isFinite(Number(value)) ? null : Number(value);

/** How many lamps of the field burn for a share of 0 to 100. A position, never shown as a figure. */
export const litOf = (share: number | null, lamps: number | null): number | null =>
  share === null || lamps === null ? null : Math.round((share / 100) * lamps);

/** More lights than this would be too small to count and too late to arrive. */
const MOST = 50;

/** NIFTY50 is Nifty 50. */
const indexName = (code: unknown) =>
  typeof code === "string" ? code.replace(/^NIFTY(\d*)$/, (_, n: string) => (n ? `Nifty ${n}` : "Nifty")) : "market";

/** NEW_ENTRY_ALLOWED is new entry allowed. */
const words = (value: unknown) =>
  typeof value === "string" ? value.replace(/_/g, " ").toLowerCase() : NOT_KNOWN;

function ceilingOf(regime?: Answer, posture?: Answer) {
  const from = factOf(regime, "Most in shares") ? regime : factOf(posture, "Most in shares") ? posture : undefined;
  if (!from) return null;
  const without = from.tables?.find((t) => t.title === "Not there, or old")?.rows.map((r) => String(r[0])) ?? [];
  return {
    shown: shownFact(from, "Most in shares"),
    at: numberOf(factOf(from, "Most in shares")?.value),
    posture: words(factOf(from, "Posture")?.value),
    day: day(typeof from.data?.day === "string" ? from.data.day : undefined),
    without,
  };
}

export function readMarket(answer: Answer, more: Record<string, Answer> = {}) {
  const lamps = numberOf(factOf(answer, "Members that could be judged")?.value);
  const share = numberOf(factOf(answer, "Above the 200-day average")?.value);
  const chart = answer.charts?.[0];
  const each = chart?.series["Each day"] ?? [];
  const up = more["market.uptrends"];
  const top = more["market.top_risk"];
  const inUptrend = numberOf(factOf(up, "Shares in an uptrend")?.value);
  const upLamps = numberOf(factOf(up, "Members that could be judged")?.value);
  return {
    index: indexName(answer.data?.index),
    /** Only the largest shares are "big": a wide index is not. */
    big: answer.data?.index === "NIFTY50",
    day: day(typeof answer.data?.day === "string" ? answer.data.day : undefined),
    lamps,
    lit: litOf(share, lamps === null ? null : Math.min(lamps, MOST)),
    /** Lights drawn. Above MOST one light stands for several shares. */
    drawn: lamps === null ? null : Math.min(lamps, MOST),
    share,
    above: shownFact(answer, "Above the 200-day average"),
    month: numberOf(factOf(answer, "A month earlier")?.value),
    trulyAt: inUptrend,
    truly: factOf(up, "Shares in an uptrend") ? shownFact(up, "Shares in an uptrend") : null,
    above50: shownFact(answer, "Above the 50-day average"),
    weekAgo: shownFact(answer, "A week earlier"),
    monthAgo: shownFact(answer, "A month earlier"),
    judged: shownFact(answer, "Members that could be judged"),
    zone: typeof answer.data?.zone === "string" ? answer.data.zone : NOT_KNOWN,
    health: shownFact(answer, "Breadth health"),
    series: (chart?.x ?? []).map((x, i) => ({
      day: day(String(x)), shown: figure(each[i], chart?.unit), at: numberOf(each[i]),
    })),
    uptrend: factOf(up, "Shares in an uptrend")
      ? {
          shown: shownFact(up, "Shares in an uptrend"), lamps: upLamps, lit: litOf(inUptrend, upLamps),
          zone: typeof up?.data?.zone === "string" ? up.data.zone : NOT_KNOWN,
        }
      : null,
    risk: factOf(top, "Top risk")
      ? {
          shown: shownFact(top, "Top risk"), at: numberOf(factOf(top, "Top risk")?.value),
          zone: typeof top?.data?.zone === "string" ? top.data.zone : NOT_KNOWN,
        }
      : null,
    ceiling: ceilingOf(more["market.regime_daily"], more["risk.posture"]),
    notes: answer.notes ?? [],
  };
}

export type MarketView = ReturnType<typeof readMarket>;

/** What the field means, in one short sentence. It compares and shows no figure.
 *  `when` is set for a day of the past. */
export function verdict(share: number | null, month: number | null, when?: string, big = true): string {
  if (share === null) return "How many shares are holding up is not known.";
  const most = share > 50 ? "most" : share < 50 ? "fewer than half of" : "half the";
  const shares = share > 50 && big ? "big shares" : "shares";
  const trend = month === null || month === share ? null : share < month ? "fewer" : "more";
  // "Most, but fewer" and "few, though more" turn against the first half; the others agree with it.
  const join = trend === null ? "" : (share > 50) === (trend === "fewer") ? (share > 50 ? "but" : "though") : "and";
  const tail = trend ? `, ${join} ${trend} than a month ${when ? "before" : "ago"}` : "";
  if (when) return `${when} ${most} ${shares} held up${tail}.`;
  const start = `${most[0]!.toUpperCase()}${most.slice(1)} ${shares} are holding up`;
  return `${start}${tail}.`;
}
