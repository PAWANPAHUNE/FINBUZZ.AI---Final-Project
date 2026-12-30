import type { PlaceKind } from "./scene";

/* The faces of the places that work goes to, by the rule of lib/Icon.tsx: 20 by 20, a line of 1.6,
   no fill. They are our own signs, not the marks of these companies. */
const DRAWN = {
  exchange: <><path d="M5 3.5v2M5 12v4M10 2.5v3M10 13v3.5M15 5v3M15 13.5v3"/><path d="M3.6 5.5h2.8V12H3.6zM8.6 5.5h2.8V13H8.6zM13.6 8h2.8v5.5h-2.8z"/></>,
  web: <><circle cx="10" cy="10" r="7.2"/><path d="m4 12.5 3.6-3.6 2.6 2.4 5.4-5.4"/></>,
  book: <><path d="M10 5.2C8.3 3.9 5.9 3.6 3 3.8v11.4c2.9-.2 5.3.1 7 1.4 1.7-1.3 4.1-1.6 7-1.4V3.8c-2.9-.2-5.3.1-7 1.4z"/><path d="M10 5.2v11.4M12.6 7.6l2-.2M12.6 10.4l2-.2"/></>,
  office: <><path d="M3 8 10 3.6 17 8zM4.5 8v6M8.2 8v6M11.8 8v6M15.5 8v6M3 16.4h14"/></>,
  paper: <><path d="M5 2.5h6.5L15.5 6.5v11H5z"/><path d="M11.5 2.5v4h4M7.5 10.5h5M7.5 13.5h5"/></>,
  lists: <><path d="M7 5h10M7 10h10M7 15h10M3.4 5v.1M3.4 10v.1M3.4 15v.1"/></>,
  store: <><ellipse cx="10" cy="5" rx="6.2" ry="2.4"/><path d="M3.8 5v10c0 1.3 2.8 2.4 6.2 2.4s6.2-1.1 6.2-2.4V5M3.8 10c0 1.3 2.8 2.4 6.2 2.4s6.2-1.1 6.2-2.4"/></>,
  words: <><path d="M3 4.5h14v9H9.5L6 16.5v-3H3z"/><path d="M6.5 8h7M6.5 10.5H11"/></>,
  finder: <><circle cx="8.8" cy="8.8" r="5.3"/><path d="m13 13 4 4"/></>,
  sum: <><path d="M4 6.6h5M6.5 4.1v5M11.6 6.6h4.6M4.6 12l3.8 3.8M8.4 12l-3.8 3.8M11.6 12.6h4.6M11.6 15.4h4.6"/></>,
  program: <><path d="m6.5 6-4 4 4 4M13.5 6l4 4-4 4M11.4 4l-2.8 12"/></>,
  agent: <><circle cx="10" cy="10" r="6.4"/><path d="M7.4 8.2a3.4 3.4 0 0 1 2.6-1.6"/></>,
  notes: <><path d="m4 16 .8-3.4L13.4 4l2.6 2.6-8.6 8.6zM11.6 5.8l2.6 2.6"/></>,
  owned: <><path d="M3.5 6.5h13V16h-13z"/><path d="M7 6.5V4h6v2.5M3.5 10.6h13M10 9.4v2.4"/></>,
  shield: <><path d="M10 2.8 16 5v4.6c0 3.6-2.4 6.2-6 7.6-3.6-1.4-6-4-6-7.6V5z"/></>,
  bill: <><path d="M4.5 2.8h11v14.4l-2.2-1.4-1.8 1.4-1.8-1.4-1.6 1.4-1.8-1.4-1.8 1.4z"/><path d="M7.4 6.8h5.2M7.4 10h5.2"/></>,
  line: <><path d="M3 3.5V16.5h14"/><path d="m5.6 12.6 3.2-4 2.6 2.4 4.8-5.6"/></>,
  parts: <><path d="M10 2.8a7.2 7.2 0 1 0 7.2 7.2H10z"/><path d="M12.6 2.5a7.2 7.2 0 0 1 4.9 4.9h-4.9z"/></>,
  tool: <><path d="M3.5 10h13M10 3.5v13"/><circle cx="10" cy="10" r="3.1"/><circle cx="10" cy="10" r="7.2"/></>,
  sieve: <><path d="M3 4h14l-5.2 6.4V16l-3.6-1.8v-3.8z"/></>,
  curve: <><path d="M3 13.5h4.4l6-7H17"/><path d="M3 10h14" strokeDasharray="1.4 2.4"/></>,
} as const;
type Drawn = keyof typeof DRAWN;

const SOURCES: [RegExp, Drawn][] = [
  [/\b(NSE|BSE|MCX|exchange)\b/i, "exchange"], [/rule ?book/i, "book"], [/yahoo|stooq|alpaca|finnhub/i, "web"], [/\b(RBI|SEBI|AMFI|government|ministry|SEC)\b/i, "office"],
  [/filing|report|file|document/i, "paper"], [/members|index/i, "lists"], [/news|headline|rss/i, "words"],
];
const SERVICES: [RegExp, Drawn][] = [
  [/^risk\./, "shield"], [/^(tax|income)\./, "bill"], [/^(data|market|charts?|research|value)\./, "line"], [/^(portfolio|goals)\./, "parts"], [/^sums\./, "sum"],
  [/^screens?\./, "sieve"], [/^options\./, "curve"], [/^(quant|backtest|strategy|practice)\./, "exchange"], [/^(journal|memory)\./, "notes"], [/^(files|report)\./, "paper"], [/^(news|events)\./, "words"],
];
const FIXED: Partial<Record<PlaceKind, Drawn>> = { finder: "finder", sum: "sum", program: "program", agent: "agent" };

export function markOf(place: { id: string; kind: PlaceKind; name: string }): Drawn {
  if (place.kind === "yours") return place.id === "yours:notes" ? "notes" : "owned";
  if (place.kind === "source") return SOURCES.find(([is]) => is.test(place.name))?.[1] ?? "store";
  return FIXED[place.kind] ?? SERVICES.find(([is]) => is.test(place.id.replace(/^service:/, "")))?.[1] ?? "tool";
}

/** The face of a place. It always stands beside the name. */
export const Mark = ({ of }: { of: { id: string; kind: PlaceKind; name: string } }) => (
  <svg className="icon" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{DRAWN[markOf(of)]}</svg>
);
