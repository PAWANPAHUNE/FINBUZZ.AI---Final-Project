import type { Answer } from "../../api/types";
import { change, day, figure } from "../../lib/figures";

const factOf = (answer: Answer | undefined, label: string) => answer?.facts?.find((f) => f.label === label);
const HEAVY = "Weighty events";
const MOST_DRAWN = 36, MOST_LARGE = 8;

interface Kept {
  at?: string; title?: string; tone?: string; reports?: number; symbols?: string[];
  weight?: number | null; move?: number | null; link?: string;
}

export function readNews(answer: Answer, more: Record<string, Answer> = {}) {
  const kept = (answer.data?.stories ?? []) as Kept[];
  const count = factOf(answer, HEAVY)?.value;
  // The server sends the weightiest first and says how many are weighty.
  const stories = kept.map((s, i) => ({
    id: i,
    iso: String(s.at ?? "").slice(0, 10),
    day: day(String(s.at ?? "").slice(0, 10)),
    title: String(s.title ?? ""),
    tone: s.tone ?? "not clear",
    share: s.symbols?.[0] ?? "",
    shares: s.symbols ?? [],
    told: typeof s.reports === "number" ? figure(s.reports) : null,
    move: typeof s.move === "number" ? change(s.move, "%") : null,
    heavy: i < Math.min(MOST_LARGE, typeof count === "number" ? count : 0),
    link: s.link?.startsWith("https://") ? s.link : null,
  }));
  const dates = [...new Set(stories.map((s) => s.iso))].sort();
  // Every story of one day and share has the same weight, so the order of the server says nothing of the
  // story. Among several shares the move of the price does, and it can be read under the story.
  const many = new Set(stories.map((s) => s.share)).size > 1;
  const moved = many ? kept.reduce((best, s, i) => (typeof s.move === "number" && Math.abs(s.move) > Math.abs(kept[best]?.move ?? 0) ? i : best), -1) : -1;
  const toneTable = answer.tables?.find((t) => t.title === "Tone for each share");
  const tones = toneTable?.rows.map((r) => ({
    share: String(r[0]), good: Number(r[1]), bad: Number(r[2]), mixed: Number(r[3]), unclear: Number(r[4]),
  })) ?? [];
  const others = answer.tables?.find((t) => t.title === "From the same feed, does not name the company")
    ?.rows.map((r) => String(r[4])) ?? [];
  // A calendar that could not be read says nothing about what lies ahead: that is not "none".
  const shown = new Set(stories.flatMap((s) => s.shares));
  const next = [more["news.catalysts"], more["news.calendar"]]
    .flatMap((a) => a?.tables?.find((t) => t.title === "Ahead")?.rows ?? [])
    .find((r) => shown.has(String(r[1])))?.[0];
  return {
    shares: [...new Set([...stories.flatMap((s) => s.shares), ...tones.map((t) => t.share)])].filter(Boolean),
    days: dates.map((iso) => ({ iso, label: day(iso), stories: stories.filter((s) => s.iso === iso) })),
    /** The weightiest of them stand in the picture. More than these nobody takes in at one look. */
    drawn: new Set(stories.slice(0, MOST_DRAWN).map((s) => s.id)),
    first: stories[moved] ?? stories[0] ?? null,
    moved: moved >= 0,
    weighty: factOf(answer, HEAVY) ? figure(count) : null,
    events: factOf(answer, "Events") ? figure(factOf(answer, "Events")?.value) : null,
    tones,
    others,
    ahead: typeof next === "string" ? day(next) : null,
  };
}

export type News = ReturnType<typeof readNews>;
export type Story = NonNullable<News["first"]>;

/** The large figure and what it counts. When nothing carries weight, a large 0 says nothing the verdict does not. */
export function headOf({ weighty, events }: Pick<News, "weighty" | "events">) {
  if (!weighty || weighty === "0") return { figure: undefined, under: undefined };
  return { figure: weighty, under: events ? `of ${events} ${events === "1" ? "story" : "stories"} came on a day of a large move` : undefined };
}

/** What the news means, in one short sentence. It compares counts and shows none. */
export function verdict(view: News, names: Record<string, string> = {}): string {
  if (!view.days.length) return view.events === "0" ? "Nothing new names these shares." : "No news came back.";
  const first = view.first?.share ?? "", whose = names[first] ?? first;
  // Of several shares it matters which one to read about first.
  if (view.weighty === "0") return "None of this news came on a day of a large move.";
  if (view.shares.length > 1) return view.moved ? `Start with ${whose}: its price moved most on a day with news.` : "Much was said about these shares.";
  const sum = (key: "good" | "bad" | "mixed" | "unclear") => view.tones.reduce((all, t) => all + t[key], 0);
  const [good, bad, mixed, unclear] = [sum("good"), sum("bad"), sum("mixed"), sum("unclear")];
  if (unclear > good + bad + mixed) return `Much talk about ${whose}, little of it clearly good or bad.`;
  if (bad > good) return `More bad news than good about ${whose}.`;
  if (good > bad) return `More good news than bad about ${whose}.`;
  return `Good and bad news about ${whose} weigh about the same.`;
}

/** How large a drop may be, so that the fullest day still fits into its column. */
export function dropSize(days: { light: number; heavy: number }[], wide: number, high: number): number {
  const rows = (many: number, size: number) => Math.ceil(many / Math.max(1, Math.floor((wide + GAP) / (size + GAP)))) * (size + GAP);
  for (let size = LARGEST; size > SMALLEST; size--) if (size * LARGER <= wide && days.every((d) => rows(d.light, size) + rows(d.heavy, size * LARGER) <= high)) return size;
  return SMALLEST;
}
export const GAP = 7, LARGER = 1.55;
const LARGEST = 30, SMALLEST = 15;
