import type { SourceRef } from "../api/types";

// How a source is called on a page. The names are those of src/finbuzz/data/sources.yaml, and
// sources.test.ts compares the two: a new source without a name here fails.

export const SOURCES: Record<string, string> = {
  you: "You", rulebook: "Finbuzz's rule book", synthetic: "Made-up data", fixture: "Made-up data",
  yahoo: "Yahoo Finance",
  nse_files: "NSE (stock exchange)",
  nse_old_days: "NSE (earlier years)",
  index_history: "Lists of past index members",
  amfi: "AMFI fund values",
  mfapi: "mfapi.in fund values",
  mospi: "MoSPI statistics",
  treasury: "US Treasury",
  cftc: "CFTC positions",
  bls: "US Bureau of Labor Statistics",
  nyfed: "New York Fed",
  fred: "FRED",
  frankfurter: "European Central Bank rates",
  sec: "SEC EDGAR",
  rbi_feed: "RBI press releases",
  rbi_rates: "RBI rates",
  nsdl: "NSDL foreign investment",
  sebi_feed: "SEBI feed",
  pib_feed: "PIB feed",
  nse_feed: "NSE announcement feeds",
  google_news: "Google News",
  economic_times: "Economic Times",
  mint: "Mint",
  businessline: "BusinessLine",
  cnbctv: "CNBC-TV18",
  binance: "Binance public prices",
  coingecko: "CoinGecko",
  upstox: "Upstox",
  fyers: "FYERS",
  breeze: "ICICI Direct Breeze",
  angel: "Angel One",
  alpaca: "Alpaca market data",
  fmp: "Financial Modeling Prep",
  tavily: "Tavily web search",
};

/** "NSE (stock exchange)" for nse_files. What is not in the list keeps its own name. */
export const sourceName = (provider: string): string => SOURCES[provider] ?? provider;

/** What a source gave, as the services write it before the colon (services/kit.py). */
const KINDS: Record<string, [string, string]> = {
  prices: ["prices", "shares"], instrument: ["name and kind", "shares"], members: ["members", "index lists"], splits: ["splits", "shares"],
  actions: ["splits and dividends", "shares"], figures: ["figures", "series"], nav: ["fund values", "funds"], minutes: ["prices by the minute", "shares"],
  chain: ["options and futures", "shares"], notice: ["company notices", "shares"],
};

/** What was read, one line for each source and kind, without a code name in it. The oldest day counts. */
export function readOf(sources: readonly SourceRef[]): { name: string; what: string; at: string }[] {
  const found = new Map<string, { name: string; kind: string; about: Set<string>; at: string }>();
  for (const s of sources) {
    const plain = s.dataset.replace(/ \(with [^)]*\)$/, ""), [kind, about] = s.provider === "rulebook" ? ["rule", plain] : /^(\w+):(.+)$/.exec(plain)?.slice(1) ?? [];
    const known = kind && (kind === "rule" || KINDS[kind]) ? kind : "", name = sourceName(s.provider), key = `${name} ${known || plain}`;
    const one = found.get(key) ?? { name, kind: known, about: new Set<string>(), at: s.retrieved_at };
    one.about.add(known ? about! : plain);
    if (s.retrieved_at < one.at) one.at = s.retrieved_at;
    found.set(key, one);
  }
  return [...found.values()].map(({ name, kind, about, at }) => {
    const [first] = about, n = about.size;
    if (!kind) return { name, what: first!, at };
    if (kind === "rule") return { name, what: n === 1 ? "one rule" : `${n} rules`, at };
    const [what, many] = KINDS[kind]!;
    return { name, what: `${what} of ${n === 1 ? first!.split(":").at(-1) : `${n} ${many}`}`, at };
  });
}
