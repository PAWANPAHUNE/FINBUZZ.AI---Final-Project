import type { Answer } from "../../api/types";
import { change, day, direction, money, percent, rough } from "../../lib/figures";
import { fact, num, rows, text } from "./answer";

export interface Holding {
  symbol: string;
  name: string;
  /** Percent of the whole, for the height on screen. */
  share: number;
  shareText: string;
  /** The same for one look, without places. */
  shareShort: string;
  valueText: string;
  gainText: string;
  gainDirection: -1 | 0 | 1;
  over: boolean;
  /** "share", "fund" …; empty where the answer does not say it. */
  kind: string;
}

/** One fall of the past, on what is held today. */
export interface Fall {
  name: string;
  year: string;
  lossText: string;
  /** Loss as a part of everything, only for choosing a word. */
  part: number;
  /** Some shares did not exist then, so an index stands in for them. */
  partial: boolean;
  /** `keep`: the part of the column that stays, for the height on screen. */
  each: Map<string, { keep: number; text: string; short: string; standIn: boolean }>;
}

export interface Book {
  totalText: string | null;
  /** Why there is no value of all, in the words of the server. */
  whyNoTotal: string;
  pricesOf: string;
  holdings: Holding[];
  /** The most that one share should be. `own`: the person set it. */
  mark: { at: number; text: string; own: boolean } | null;
  gain: -1 | 0 | 1 | null;
  /** How much it is, without a sign. */
  gainText: string;
  /** The limit for one share that is saved under Risk limits. Empty: none is saved. */
  account: "" | "kept" | "broken" | "not verified";
  /** How the limits, or the usual marks, stand together. */
  limits: "kept" | "broken" | "unsure" | "none";
  own: boolean;
  falls: Fall[];
  worst: Fall | null;
}

interface Limit { limit?: { what?: string; most?: string | null }; status?: string }

export function readBook(answer: Answer, more: Record<string, Answer> = {}, names: Record<string, string> = {}): Book {
  const source = [more["portfolio.health"], answer, more["risk.exposure"]].find((a) => rows(a, "Holdings").length > 0);
  const worth = fact(source, "Value today") ?? fact(source, "Value of all holdings"), total = num(worth?.value);
  const limits = (source?.data?.limits ?? []) as Limit[];
  const one = limits.find((l) => l.limit?.what === "one_holding" && num(l.limit.most) !== null);
  const mark = one ? { at: num(one.limit!.most)!, text: percent(one.limit!.most), own: source?.data?.own_limits === true } : null;
  const gain = fact(source, "Gain on paper")?.value;
  const saved = source?.data?.account_limit as { state?: Book["account"]; above?: string[] } | undefined;

  const holdings = rows(source, "Holdings").map((r): Holding => {
    const symbol = text(r.Symbol), share = num(r.Share) ?? 0;
    return {
      symbol, share,
      name: names[symbol] ?? symbol,
      shareText: percent(r.Share),
      shareShort: rough(r.Share, "%"),
      valueText: money(r.Value),
      gainText: num(r["Gain on paper"]) === null ? "" : change(r["Gain on paper"], "INR"),
      gainDirection: direction(r["Gain on paper"]),
      kind: text(r.Kind),
      over: (one?.status === "broken" && share > mark!.at) || !!saved?.above?.includes(symbol),
    };
  }).sort((a, b) => b.share - a.share);

  const falls = readFalls(more["risk.crisis_replay"], total);
  const states = limits.map((l) => l.status);
  return {
    totalText: total === null ? null : rough(total, "INR"),
    whyNoTotal: total === null ? `The value of it all is not known${worth?.how ? `: ${worth.how}` : ""}.` : "",
    pricesOf: day(source?.as_of),
    holdings, mark, falls,
    gain: num(gain) === null ? null : direction(gain),
    gainText: num(gain) === null ? "" : rough(Math.abs(num(gain)!), "INR"),
    account: saved?.state ?? "",
    limits: !states.length ? "none" : states.includes("broken") ? "broken" : states.every((s) => s === "ok") ? "kept" : "unsure",
    own: source?.data?.own_limits === true,
    worst: falls.reduce<Fall | null>((most, f) => (!most || f.part > most.part ? f : most), null),
  };
}

/** The replay of the past on these same holdings. One that was made for others is not used. */
function readFalls(answer: Answer | undefined, total: number | null): Fall[] {
  if (!answer || !total || num(fact(answer, "Value today")?.value) !== total) return [];
  const each = rows(answer, "Each holding");
  return rows(answer, "Falls").flatMap((r): Fall[] => {
    const name = text(r.Fall), loss = num(r["Loss with an index for the rest"] ?? r["Loss of shares listed then"]);
    if (loss === null) return [];
    return [{
      name,
      year: /\d{4}/.exec(name)?.[0] ?? name,
      lossText: rough(-Math.abs(loss), "INR"),
      part: Math.max(0, -loss / total),
      partial: num(r["Part listed then"]) !== 100,
      each: new Map(each.filter((e) => e.Fall === name && num(e.Change) !== null)
        .map((e) => [text(e.Symbol), { keep: Math.max(0, 1 + num(e.Change)! / 100), text: change(e.Change, "%"), short: rough(e.Change, "%", change), standIn: e.From !== "its own prices" }])),
    }];
  });
}

/** A part of the whole as a person would say it. */
export function partOf(part: number): string {
  if (part < 0.08) return "a small part";
  if (part < 0.15) return "about a tenth";
  if (part < 0.23) return "about a fifth";
  if (part < 0.3) return "about a quarter";
  if (part < 0.34) return "about a third";
  if (part < 0.42) return "more than a third";
  if (part < 0.48) return "almost half";
  return part < 0.53 ? "about half" : "more than half";
}

/** What it means, in one short sentence without a figure. */
export function verdictOf(book: Book, fall: Fall | null): string {
  if (fall) return `A fall like ${fall.year} would take ${partOf(fall.part)} of it.`;
  const stands = book.gain === null ? "This is what you own" : book.gain > 0 ? `You are up ${book.gainText}` : book.gain < 0 ? `You are down ${book.gainText}` : "You are where you began";
  const over = book.holdings.filter((h) => h.over), named = over.length < 3 ? over.map((h) => h.name).join(" and ") : `${over.length} shares`;
  if (over.length && book.account === "broken") return `${stands}, ${book.gain === -1 ? "and" : "but"} ${named} ${over.length > 1 ? "are" : "is"} above your limit.`;
  if (over.length) return `${stands}, ${book.gain === -1 ? "and" : "but"} a lot rests on ${named}.`;
  if (!book.own && book.account === "kept") return `${stands}, and no share is above your limit.`;
  if (!book.own && book.account === "not verified") return `${stands}, but your limit could not be checked in full.`;
  const what = book.own ? "limit" : "usual mark";
  if (book.limits === "broken") return `${stands}, but one ${what} or more is not kept.`;
  if (book.limits === "unsure") return `${stands}, but not every ${book.own ? "limit" : "mark"} could be checked.`;
  return book.limits === "kept" ? `${stands}, and every ${what} is kept.` : `${stands}.`;
}
