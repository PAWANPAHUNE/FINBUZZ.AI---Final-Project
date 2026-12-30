import type { Answer, Value } from "../../api/types";
import { change, day as dayOf, direction, money, percent } from "../../lib/figures";

export interface Session { day: string; move: string; way: -1 | 0 | 1; words: string }
export interface Story { at: number; when: string; share: string; own: boolean; kind: string; tone: string; headline: string; link: string }
export interface Look { what: string; why: string; link?: string; go?: string; act: string }

type Row = Record<string, Value>;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** Kinds that say little about the company itself. */
const LIGHT = new Set(["other", "dividend", ""]);

const text = (value: unknown) => (value === null || value === undefined ? "" : String(value));
const num = (value: unknown): number | null => (text(value) === "" || !Number.isFinite(Number(value)) ? null : Number(value));
const rows = (a: Answer | undefined, title: string): Row[] => {
  const t = a?.tables?.find((x) => x.title === title);
  return (t?.rows ?? []).map((r) => Object.fromEntries(t!.columns.map((c, i) => [c, r[i] ?? null])));
};
const lines = (a: Answer | undefined, about?: string) =>
  rows(a, "The brief").filter((r) => !about || r.About === about).map((r) => text(r.What));

/** rose 0.71%, fell 0.96%. The figure is the answer's own, without its sign. */
const rose = (value: Value) => {
  const way = direction(value);
  return way === 0 ? "did not move" : `${way > 0 ? "rose" : "fell"} ${percent(Math.abs(Number(value)))}`;
};
const moveIn = (line: string | undefined) => line?.match(/a move of ([-−]?[\d.]+)%/)?.[1]?.replace("−", "-") ?? null;

/** "26 Dec 2026 15:05" as a place on the line, in minutes. */
function minutes(told: string): number | null {
  const [, date, month, year, hour, minute] = told.match(/^(\d{1,2}) (\w{3}) (\d{4}) (\d{2}):(\d{2})$/) ?? [];
  const at = MONTHS.indexOf(month ?? "");
  return at < 0 ? null : Date.UTC(Number(year), at, Number(date), Number(hour), Number(minute)) / 60000;
}

export function readDay(answer: Answer, more: Record<string, Answer> = {}) {
  const all = [answer, ...Object.values(more)];
  const review = [answer, more["market.closing_review"]].find((a) => rows(a, "Sectors of the day").length > 0);
  const { session, iso } = readSession(answer, more["market.board"], review);
  // The review of another day says nothing about this one.
  const same = review && review.data?.day === iso ? review : undefined;
  const wide = lines(same).map((l) => l.match(/gainers (\d+).*losers (\d+)/)).find(Boolean);
  const moved = rows(same, "Sectors of the day");
  const best = moved[0], worst = moved.at(-1);

  const events = more["risk.events"];
  const without = (events?.data?.without ?? []) as string[], withEvent = (events?.data?.with_event ?? []) as unknown[];
  const owned = new Set([...without, ...withEvent.map(text)]);
  const until = events?.headline.match(/until (\d{1,2} \w{3} \d{4})/)?.[1];
  const ahead = [...rows(events, "Events"), ...rows(answer, "Dates ahead")]
    .map((r) => ({ day: dayOf(text(r.Day)), who: text(r.For ?? r.Who), what: text(r.What) }));

  const stories = readStories(all, owned);
  return {
    session,
    closed: answer.headline.startsWith("The Indian market is closed today"),
    /** The day this briefing was made for. */
    made: dayOf(text(answer.data?.day)),
    first: answer.headline.includes("This is the first one"),
    changed: rows(answer, "What changed").map((r) => ({ what: text(r.State), before: text(r.Before), now: text(r.Now) })),
    width: wide ? { rose: wide[1]!, fell: wide[2]! } : null,
    sectors: best && worst && best !== worst
      ? { best: text(best.Sector), bestMove: change(best.Move, "%"), worst: text(worst.Sector), worstMove: change(worst.Move, "%") }
      : null,
    // The exchange rate rises when the rupee falls: in this row it would read the wrong way round.
    night: lines(answer, "The night").filter((l) => !l.startsWith("Exchange rate") && moveIn(l) !== null)
      .map((l) => ({ name: l.split(":")[0]!, words: rose(moveIn(l)) })),
    stories,
    dates: events ? { shares: owned.size, until: until ?? "", ahead } : null,
    money: readMoney(more["report.daily"]),
    looks: readLooks(stories, ahead, lines(answer, "Regime")[0]),
    gaps: rows(answer, "Not there, or old").map((r) => text(r.What)),
  };
}

export type DayView = ReturnType<typeof readDay>;

/** What the day means for the person, in one short sentence without a figure. */
export function verdict({ session, width, stories, money }: Pick<DayView, "session" | "width" | "stories" | "money">): string {
  const more = width ? Math.sign(Number(width.rose) - Number(width.fell)) : null;
  const way = more || session?.way || 0;
  const market = !session ? "How the market ended is not known" : way === 0 ? "The market hardly moved"
    : `${more ? "Most shares" : "The market"} ${way > 0 ? "rose" : "fell"}`;
  // Several portfolios can go different ways. Then no single word is true.
  const own = money.length && money.every((m) => m.way === money[0]!.way) ? money[0]!.way : null;
  if (own) {
    const word = own > 0 ? "gained" : "lost";
    return own === way ? `${market}, and what you own ${word} with ${more ? "them" : "it"}.` : `${market}, ${session ? "but" : "and"} what you own ${word}.`;
  }
  const named = new Set(stories.filter((s) => s.own).map((s) => s.share)).size;
  if (named) return `${market}, and ${named === 1 ? "one you own is" : `${named} you own are`} in the news.`;
  return stories.length ? `${market}, and one of your ideas is in the news.` : `${market}. No news on what you own was found.`;
}

function readSession(answer: Answer, board: Answer | undefined, review: Answer | undefined): { session: Session | null; iso: string } {
  const saved = (board?.data?.rows as Record<string, { day?: string; change?: number }> | undefined)?.NIFTY50;
  const line = [...lines(answer), ...lines(review)].find((l) => l.startsWith("Nifty 50:") && moveIn(l) !== null);
  const move = saved?.change ?? moveIn(line);
  if (move === null || move === undefined) return { session: null, iso: "" };
  const proof = rows(answer, "Where its figures come from").map((r) => text(r.Figure)).find((f) => f.includes("Nifty 50"));
  const iso = saved?.day ?? proof?.match(/\d{4}-\d{2}-\d{2}/)?.[0] ?? text(review?.data?.day);
  return { iso, session: { day: dayOf(iso), move: change(move, "%"), way: direction(move), words: rose(move) } };
}

function readStories(all: Answer[], owned: Set<string>): Story[] {
  const found = new Map<string, Story>();
  for (const a of all)
    for (const r of [...rows(a, "News of the night"), ...rows(a, "News on your shares")]) {
      const at = minutes(text(r["First told"]));
      if (at === null || found.has(text(r.Story))) continue;
      const share = text(r.Share);
      found.set(text(r.Story), {
        at, share, own: owned.has(share), when: text(r["First told"]).replace(/ (\d{2}:\d{2})$/, ", $1"),
        kind: text(r.Kind), tone: text(r.Tone), headline: text(r.Headline), link: text(r.Story),
      });
    }
  return [...found.values()].sort((a, b) => a.at - b.at);
}

function readMoney(daily: Answer | undefined) {
  const t = daily?.tables?.filter((x) => x.title === "Your portfolios today") ?? [];
  return t.flatMap((one) => {
    const at = one.columns.indexOf("Change since the close before"), unit = one.units[at] === "USD" ? "USD" : "INR";
    return one.rows.filter((r) => num(r[at]) !== null).map((r) => {
      const way = direction(r[at]);
      return { name: text(r[0]), way, words: way === 0 ? "did not change" : `${way > 0 ? "gained" : "lost"} ${money(Math.abs(Number(r[at])), unit)}` };
    });
  });
}

/** At most three, in this order: a date ahead, the newest stories of substance, the ceiling of the method. */
function readLooks(stories: Story[], ahead: { day: string; who: string; what: string }[], regime: string | undefined): Look[] {
  const looks: Look[] = ahead.slice(0, 1).map((d) => ({ what: `${d.who}: ${d.what}`, why: `The date is ${d.day}.`, go: "risk.events", act: "See all dates" }));
  const [, of, most, rest] = regime?.match(/worked out for (.+?): at most ([\d.]+%)(.*)$/) ?? [];
  const kinds = new Set<string>();
  for (const s of [...stories].reverse()) {
    if (LIGHT.has(s.kind) || kinds.has(s.kind) || looks.length >= (most ? 2 : 3)) continue;
    kinds.add(s.kind);
    looks.push({
      what: s.headline, link: s.link, act: "Read the story",
      why: `It is about ${s.share}${s.own ? ", which you own" : ", one of your trade ideas"}. Filed under ${s.kind}, tone ${s.tone}.`,
    });
  }
  if (most)
    looks.push({
      what: `At most ${most} in shares`, go: "portfolio.health", act: "See what I hold",
      why: `The daily method says so for ${of}${rest?.includes("only part") ? ", from only part of the scores" : ""}. It is a limit to compare with, not advice.`,
    });
  return looks;
}
