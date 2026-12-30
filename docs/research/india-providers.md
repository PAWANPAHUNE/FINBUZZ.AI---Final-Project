# India data and broker provider matrix

Checked 2026-12-14. Nothing was bought, signed up for or scraped. This is research, not legal advice.

**Evidence tags**

| Tag | Meaning |
|---|---|
| **V** | VERIFIED. Read directly on the provider's own page or document |
| **S** | SECONDARY. A third-party page, a forum post, or a search-engine excerpt of an official page we could not open |
| **U** | UNKNOWN. Not found, or the page was blocked |

`[N1]`-style codes point to the source register in section 9. Every source was checked on 2026-12-14. Prices exclude tax unless stated.

## 1. What matters most

1. **Best ₹0 private source: Upstox.** Its policy allows storing data, backtesting, ML research and paper trading for your own private use, with no separate exchange licence. It bans showing the data to anyone else. [U1]
2. **No broker feed can power the product.** Upstox and Zerodha both say no to display for other users. [U1][K1][K3]
3. **Exchange data under ₹5,000/month does exist, but only for individual use.** BSE's end-of-day bhavcopy costs ₹35,000/year for individual use, about ₹2,917/month. Redistribution costs ₹1,50,000/year. The tariff is dated February 2025. [B1]
4. **Web and MCP may be billed twice.** NSE charges end-of-day data per display medium, plus 50% of the product fee for each extra delivery channel. How an MCP server is counted is unknown. [N1]
5. **EODHD does not list any Indian exchange today.** Do not plan on it for India. [E1]
6. **Cheap global plans can be view-only.** Twelve Data's Grow plan says data "cannot be programmatically processed, stored, transformed, or redistributed". [T1]
7. **No provider's terms that we read clearly allow sending data to a third-party AI model.** Treat this right as missing until it is given in writing.
8. **No source was found for point-in-time index membership, delisted Indian shares or as-first-reported fundamentals.** Survivorship-free backtests are blocked until a vendor confirms these.

## 2. Rights matrix

Y = allowed, N = not allowed, ? = unknown. "Own use" means the account holder only.

| Provider | Store | Display to users | Derived data | Use with an LLM | Redistribute by MCP | Evidence |
|---|---|---|---|---|---|---|
| NSE Data & Analytics (licensed) | By agreement | Y, priced per medium | External use needs a separate agreement and fee (S) | ? | Only with written consent for feeds (V) | [N1][N3] |
| NSE website | Personal, non-commercial downloads (S) | N (S) | ? | ? | N (S) | [N4][N5] |
| BSE (licensed) | By agreement | Y, at the redistribution price (V) | ? | ? | ?, ask | [B1] |
| BSE website | Personal, non-commercial downloads (V) | N without permission (V) | N without permission (V) | ? | N (V) | [B2] |
| Upstox | Y, own use, no time limit (V) | N, free or paid (V) | Own research: Y. Sharing: ? | ? | N (V) | [U1] |
| Zerodha Kite Connect | N: no databases or permanent copies (V) | N (V) | N: no derivative works (V) | ? | N (V) | [K1][K3] |
| Dhan | ? | ? | ? | ? | ? | Terms page returned no text |
| Angel One SmartAPI | ? | N (S, forum moderator) | ? | ? | N (S) | [A1] |
| Fyers | ? | ? | ? | ? | ? | API terms page returned 404 |
| TrueData | Own use (V) | N without exchange approval (V) | ? | ? | N without exchange approval (V) | [D1] |
| Global Datafeeds | Personal use (S) | Needs exchange agreement and fees (S) | ? | ? | Needs exchange agreement (S) | [G1] |
| EODHD personal | Y, private (V) | N (V) | ? | ? | N (V) | [E2] |
| Twelve Data Grow | N (V) | View-only, internal (V) | N (V) | ? | N (V) | [T1] |
| Twelve Data Ultra | Internal (V) | N (V) | Y if it cannot be reversed; sharing is limited (V) | ? | N (V) | [T1][T3] |
| Twelve Data Venture | Internal (V) | Y, but non-US prices need extra approval (V) | Y if it cannot be reversed (V) | ? | N: no raw feeds or APIs unless licensed (V) | [T2][T3] |
| Finnhub | Delete when the plan ends (V) | N without written approval (V) | N: covers "derived results" too (V) | ? | N (V) | [F1] |
| FMP | ? | Needs a display and licensing agreement (S) | ? | ? | N without an agreement (S) | [M1] |
| yfinance / Yahoo | ? | N: API is for personal use (V) | ? | ? | N | [Y1] |
| AMFI website | N: no significant portion (V) | N (V) | N (V) | ? | N (V) | [O1] |
| MoSPI API and MCP | ? (code is MIT; data terms not found) | ? | ? | Offered for AI assistants (V) | ? | [O2] |
| RBI DBIE | Excel download offered (S) | ? | ? | ? | ? | [O3] |
| Accord, CMOTS, Capitaline, FinEdge, IndianAPI | ? | ? | ? | ? | ? | No terms could be read |

**A vendor running its own MCP server does not give Finbuzz the right to relay its data.** Zerodha, Upstox, Dhan and EODHD all run or advertise one. Their rights cover their service, not ours.

**Is building Finbuzz "private use"?** Upstox does not define this for someone developing a future commercial product. Working default: one person, one account, local machine, nobody else sees the data. Ask before going further.

## 3. Coverage and fitness

Y = documented, N = not offered or not listed, ? = unknown.

| Provider | EOD | Intraday | Corp. actions | Fundamentals | Filings | Results dates | Shareholding | Option chain | Index members | Delisted | Point-in-time | Production fit |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| NSE D&A | Y | Y | Y (S) | Y (S) | Y (S) | ? | Y (S) | Data yes; chain API ? | Separate company | ? | ? | Yes, once licensed |
| BSE | Y | Y | Y | Results | Y | Y | Y | Derivatives data | ? | ? | ? | Yes, once licensed |
| NSE Indices | Index values | ? | - | - | - | - | - | - | Y (S), history ? | - | ? | Yes, once licensed |
| Upstox | Y | Y | Y | Y | N | ? | Y | Y | ? | ? | N: no filing dates seen | Private only |
| Kite Connect | Y | Y | N | N | N | N | N | Not documented as a chain | N | N | N | Execution only |
| Dhan | Y | Y | ? | "Company Info API" | ? | ? | ? | Y | ? | ? | ? | Private only until terms are read |
| Angel One | Y (S) | Y (S) | ? | ? | ? | ? | ? | ? | ? | ? | ? | Private only |
| Fyers | Y | Y | ? | ? | ? | ? | ? | ? | ? | ? | ? | Private only until terms are read |
| TrueData | Y | Y | Y | Y | Y | ? | Y | Y | ? | ? | ? | Candidate, needs exchange approval |
| Global Datafeeds | Y (S) | Y (S) | Y (S) | Y (S) | Annual reports (S) | Results (S) | Y (S) | Y (S) | ? | ? | ? | Candidate, needs exchange approval |
| EODHD | N for India | N | N | N | N | N | N | N | N | N | N | Not for India |
| Twelve Data | Y | ? | ? | Y | US only seen | ? | ? | ? | ? | ? | ? | Doubtful for India display |
| Finnhub | Listed (V) | ? | ? | Plan exists, India depth ? | ? | ? | ? | ? | ? | ? | ? | Doubtful |
| FMP | `.NS` pages exist (S) | ? | ? | ? | ? | ? | ? | ? | ? | ? | ? | Unproven for India |
| Accord ACE Datafeed | Y | Y | ? | Y | Announcements | ? | ? | Derivatives | ? | ? | ? | Candidate, by quote |
| Capitaline | Y | ? | ? | Y, 55,000 listed and unlisted companies | ? | ? | ? | ? | ? | ? | ? | Candidate, by quote |
| IndianAPI | Y | ? | Y | Y | ? | ? | Y | ? | ? | ? | ? | No: source rights not stated |

Codes: NSE [N1][N2][N6], BSE [B1], NSE Indices [X1], Upstox [U2]-[U7], Kite [K2], Dhan [H1][H2], Angel [A1], Fyers [Z1], TrueData [D1][D2], GDFL [G1], EODHD [E1], Twelve Data [T4], Finnhub [F2], FMP [M2], Accord [C1], Capitaline [C2], IndianAPI [I1].

## 4. Official sources in detail

### 4.1 NSE Data & Analytics: 2026-27 domestic price file

Effective 1 April 2026. All 13 pages were read. **V** [N1]. Fees are in ₹ per year, before tax.

| Product | Capital market | F&O | Other |
|---|---|---|---|
| EOD prices (per site, per display medium) | 1,00,000 | 1,00,000 | Currency 44,000; wholesale debt 44,000 |
| EOD corporate data (per site) | - | - | 5,00,000 |
| EOD order and trade data, single site / global | 12,50,000 / 31,30,000 | 12,50,000 / 31,30,000 | Currency 1,30,000 / 3,10,000 |
| Historical trade data, single site | 1,10,000 | 1,10,000 | Wholesale debt 30,000 |
| Historical order and trade data, single site / global | 12,50,000 / 31,30,000 | 12,50,000 / 31,30,000 | Currency 1,30,000 / 3,10,000 |
| 1-minute snapshot, 15 minutes delayed (per medium) | 1,20,000 | 1,20,000 | Currency 65,000; debt 65,000 |
| 5-minute snapshot (per medium) | 4,20,000 | 4,20,000 | Currency 2,20,000; debt 2,20,000 |
| 1-minute snapshot (per medium) | 16,00,000 | 16,00,000 | Currency 8,00,000 |
| Real-time snapshot: open website / mobile app | 29,20,000 / 23,45,000 | 29,20,000 / 23,45,000 | Index feed 4,60,000 each |
| 15-minute delayed, non-display (per site) | 1,40,000 | 1,40,000 | Currency 81,250 |
| 15-minute delayed, internal display (per site) | 1,40,000 | 1,40,000 | Currency 81,250 |
| Real-time non-display L1, single site / global | 23,90,000 / 37,60,000 | 23,90,000 / 37,60,000 | Index feed 4,60,000 / 7,50,000 |
| Real-time internal display L1, single site / global | 24,40,000 / 34,50,000 | 24,40,000 / 34,50,000 | Index feed 4,00,000 / 6,40,000 |
| Real-time vendor L1, fixed fee | 25,50,000 | 25,50,000 | Index feed 4,60,000 |
| Real-time vendor, mobile add-on only | 12,25,000 | 12,25,000 | Index feed 4,60,000 |

Vendor L1 also carries monthly fees per domestic user: capital market ₹1,145 (terminal) or ₹875 (software, charting or mobile).

| Other product | Price |
|---|---|
| Corporate data, real-time | 10,60,000/yr |
| Corporate bond market data | 3,40,000/yr |
| Master data | 2,15,000/yr per site |
| Option Greeks and market analytics, for data vendors | No fixed fee. ₹150, ₹200 or ₹300 per user per month for 1-minute, 1-second or tick |
| Same, for trading members | 3,00,000 to 12,00,000/yr by use and frequency |
| Indicative NAV of ETFs | 2,00,000/yr each for equity and debt |
| Real-time data for one stock | 11,000/yr |
| Historical trade data, students and researchers | 22,000/yr per segment. Education product, not for Finbuzz |

**Notes that change our design**

- Data given to a vendor's clients "in the form of feeds" needs written consent **and** a prior licence from NSE Data & Analytics.
- Website and mobile app are two separate mediums.
- Each extra delivery channel costs a further 50% of the product's fixed fee.
- Taking several data levels costs full price for the highest level plus 25% for each lower level.
- The file does not price EOD index values, index members, delisted shares or EOD non-display use. It does not mention MCP or AI.
- Education data has a SEBI lag. Plan section 3 covers the 2026 rule.

### 4.2 NSE policies and website

The policy PDFs and NSE policy page did not load (connection reset, then timeouts). These points come from search-engine excerpts of NSE's own documents, so they are **S**.

| Point | Source |
|---|---|
| Subscribers may not redistribute market data unless their agreement allows it | [N2] |
| Deriving values for internal analysis counts as non-display use | [N3] |
| Derived data is data from which the original cannot be identified, recreated or re-engineered | [N3] |
| Sending derived data outside the subscriber's organisation needs a separate agreement and fee | [N3] |
| Subscribers may not use the data to create a financial index unless separately licensed | [N2] |
| The website bans scraping, data mining and automated collection | [N4] |
| Users may download for personal, non-commercial or educational use, with acknowledgement | [N5] |
| Corporate data covers fundamentals, announcements and shareholding patterns | [N6] |
| Participant-wise open interest and volumes are published as daily CSV files | [N7] |

**Design consequences.** Signals and screens computed from NSE data may count as non-display use. A self-built breadth index may need an index licence. Both need NSE's written answer. Nothing may depend on undocumented NSE website endpoints.

> Trap: a "NSE Market Data Policy" on `doclib.ngxgroup.com` belongs to the **Nigerian** exchange. Do not cite it.

### 4.3 BSE: domestic tariff

Tariff dated **February 2025**, the version live on bseindia.com. Whether a newer one exists is unknown. **V** [B1]. Fees are in ₹ per year, before tax.

| EOD and reference product | Individual use | Redistribution |
|---|---|---|
| Bhavcopy (QE file) | 35,000 | 1,50,000 |
| Master file | 35,000 | 1,50,000 |
| Bulk deals | 35,000 | 1,50,000 |
| Delivery volumes | 35,000 | 1,50,000 |
| EOD bulletin | 1,00,000 | 2,00,000 |

| Product with one listed price | ₹/yr |
|---|---|
| Historical OHLC, stock | 75,000 per year |
| Daily BSE market cap / scrip-level market cap | 30,000 / 3,50,000 |
| Equity L1, open website or app: 15-minute / 5-minute / real-time | 75,000 / 3,00,000 / 16,00,000 |
| 15-minute delayed equity and indices, redistribution on an open website | 5,00,000 |

| Corporate feed | Continuous | End of day |
|---|---|---|
| Announcements | 9,00,000 | 5,00,000 |
| Results | 5,00,000 | 3,00,000 |
| Shareholding pattern | 5,00,000 | 3,00,000 |
| All three, redistribution on an open website and app | 12,00,000 | - |
| Corporate actions, by internet | 6,00,000 | 5,00,000 |
| Results calendar | 3,00,000 | 3,00,000 |
| Consolidated pledge | 3,00,000 | 3,00,000 |
| Voting results | 5,00,000 | 3,00,000 |

- BSE's website terms ban copying, storing in another retrieval system, and commercial use without permission. Personal, non-commercial downloads are allowed. **V** [B2]
- Deutsche Börse stops licensing BSE India products on 31 December 2026. Contact BSE directly. **S** [B3]

### 4.4 Other official sources

| Source | What it offers | Access | Rights | Tag |
|---|---|---|---|---|
| NSE Indices [X1] | Index values and member lists with identifiers, market cap and weights, by subscription | Contact sales; price not published | Licence needed to use index data or names | S |
| NSE Indices classification [X2] | 12 macro sectors, 22 sectors, 59 industries, 197 basic industries (July 2023) | Public PDF | Reuse in a product: U | S |
| RBI DBIE [O3] | Macro, rates, banking and FX series, Excel download | The site is a script-only app we could not read. API: U | U | S |
| MoSPI [O2] | CPI, WPI, IIP, national accounts, PLFS, ASI and more | REST at `api.mospi.gov.in`; official MCP at `https://mcp.mospi.gov.in/`. No key mentioned in the README | Server code is MIT. Data terms: U | V |
| SEBI FPI page [O4] | Assets in custody, current month, sector-wise links | Public pages | U | V |
| NSDL FPI Monitor [O5] | Daily trends; fortnightly sector-wise FPI data using BSE's 22-sector list | The site reset our connection | U | S |
| CDSL [O6] | Daily FII/FPI trends. The date list we saw ended 4 April 2025 | Public page | U | V |
| AMFI [O1] | Daily and historical mutual fund NAV | Public download | Personal, non-commercial. No storing a significant portion, no derivative works | V |

## 5. Vendors in detail

### 5.1 Access, limits and price

| Vendor | Documented access | Depth and limits | Price and trial | Tag |
|---|---|---|---|---|
| TrueData | REST `https://history.truedata.in/getbars`; live `wss://push.truedata.in`. Also corporate data, announcement, mutual fund and news APIs | Ticks 5 days, minute bars 6 months, daily 10+ years. Minute-bar calls 10/s, 600/min. 6+ years of financials. The support articles may be old | API price not published. The Velocity desktop plugin (₹1,699-3,299/month) is a different product. 7-day trial advertised | V [D1]-[D4] |
| Global Datafeeds | REST and WebSocket: real-time, historical, snapshot, option chain, Greeks, fundamentals, shareholding | U | Price page exists; site returned 403. Free trial on request | S [G1] |
| EODHD | REST with API key. `delisted=1` lists delisted tickers for **supported** exchanges | 100,000 calls/day, 1,000/min on paid plans | $19.99 to $99.99/month personal. Commercial from $499/month, labelled internal use | V [E1]-[E4] |
| FMP | REST with API key | U for India | Ultimate $139/month, or $99 billed yearly | S [M1] |
| Twelve Data | REST and WebSocket with API key. NSE (`XNSE`) is end-of-day only, from Grow upwards; business plans from Venture | Credit-based: 8 to 10,946 per minute | Personal: $0, Grow from $29, Pro from $99, Ultra from $329/month. Business: Venture from $149, Enterprise from $1,099 | V [T1][T2][T4] |
| Finnhub | REST and WebSocket with API key. Lists NSE (`NS`) and BSE (`BO`) | 30 calls/s overall cap | The page's code holds figures such as 49.99 (EOD) and 3500 (all), with no billing period shown. Do not budget from them | V [F1][F2] |
| Accord Fintech | ACE Datafeed by FTP and API: prices, derivatives, announcements, company data | U | By enquiry | V [C1] |
| Capitaline | Databases and web products | U | U | V [C2] |
| CMOTS | BSE lists C-MOTS Infotech as a data provider | U | Site returned no readable text | S [C3] |
| FinEdge | Financials, ratios, prices, shareholding | U | Free tier limited to sample tickers | S [C4] |
| IndianAPI | REST hosts per plan, e.g. `https://stock.indianapi.in` for Free and Hobby | 99% uptime target | Free 500 calls/month; ₹399, ₹799, ₹1,799, ₹3,999/month (S) | V [I1], prices S [I2] |
| Tapetide | Financials, ratios, shareholding, filings for about 8,000 stocks. Claims an `available_from` date per period | 2,500 calls/day, 50,000/month | Pro+ ₹1,499/month, personal use. Enterprise for publishing. Vendor's own claims | V [I2] |

Tapetide is worth a vendor call: `available_from` is the only India point-in-time claim we found. Its exchange data rights are unknown, and it also competes with Finbuzz.

### 5.2 Why EODHD is out for India

- Its exchange list has no NSE or BSE. `XBSE` on that page is Bucharest. **V** [E1]
- Its data-partner page names no Indian exchange. **V** [E3]
- Its own footer says prices come from 100+ sources and not from exchange feeds. This sits awkwardly with the partner page, which claims direct contracts elsewhere. **V** [E2][E3]
- Old tutorials and cached ticker pages still show Indian symbols. The NSE pages we tried returned 404.

## 6. Brokers in detail

| Broker | Auth | History | Limits | Price | Tag |
|---|---|---|---|---|---|
| **Upstox** | OAuth; or a free, read-only Analytics Token valid 1 year | Daily from Jan 2000; minutes and hours from Jan 2022 | 50/s, 500/min, 2,000 per 30 min. Orders: 10/s, or 50/s for registered algos | Free. Expired F&O data needs Upstox Plus, price U | V [U2][U3][U8] |
| **Zerodha Kite Connect** | API key plus daily login token | 1 minute to daily; depth not stated | Historical 3/s, quotes 1/s, orders 10/s, 400/min, 5,000/day | Personal API free without market data; Connect ₹500/month | V [K2][K4][K5] |
| **Dhan** | Access token | 5 years intraday (1, 5, 15, 25, 60 min); daily from listing | Data 5/s and 1,00,000/day; chain 1 per 3 s (S) | Trading free; Data API ₹499 + GST/month; Pro ₹999 + GST | V [H1][H2], limits S [H3] |
| **Angel One SmartAPI** | U | Equity, F&O, commodity, currency (S) | Candles 3/s, 500/min; users report false blocks (S) | Free (S) | S [A1] |
| **Fyers** | App ID and secret | Standard: daily 5 years, intraday 1 year. Prime: 25+ and 5+ years | Standard 5/s, 50/min, 5,000/day. Prime 10/s, 500/min, 5,00,000/day | API free; Prime price U | V [Z1] |
| **Alpaca (US only)** | API key | US stocks since 2016 | Free: 200 calls/min, IEX real-time only | Free; Algo Trader Plus $99/month. No republishing without consent | V [P1][P2] |

**Upstox endpoints checked (V)**

| Need | Endpoint (base `https://api.upstox.com`) | Notes | Source |
|---|---|---|---|
| Candles | `GET /v3/historical-candle/{key}/{unit}/{interval}/{to}/{from}` | Adjustment for splits: U | [U3] |
| Option chain | `GET /v2/option/chain` | Includes Greeks; no MCX | [U4] |
| Financials | `GET /v2/fundamentals/{isin}/income-statement`, plus balance sheet, cash flow and ratios | Consolidated or standalone. Example shows four years. Period labels, no filing date seen | [U5] |
| Shareholding | `GET /v2/fundamentals/{isin}/share-holdings` | Quarterly percentages: promoters, FII, DII, public | [U6] |
| Corporate actions | `GET /v2/fundamentals/{isin}/corporate-actions` | Dividend, bonus, split, rights, with announcement, ex and record dates | [U6] |
| FII and DII flows | `GET /v2/market/fii`, `GET /v2/market/dii` | Only from 1 April 2026 | [U7] |
| News | `GET /v2/news` | Last 7 days | [U7] |

**Warnings**

- **Upstox Business API onboarding is paused**, with no date. This is the route for apps with other users. [U1]
- **Upstox order calls need a registered static IP.** Market-data calls with the Analytics Token do not. [U1][U8]
- **Kite bans "virtual/mock trading apps".** Do not connect Finbuzz paper trading to Kite data. [K1]
- All broker routes require the founder to hold an account with that broker.

## 7. Recommendations

### (a) Data need to source

| Need | Private development | Commercial | Gap |
|---|---|---|---|
| EOD prices | Upstox | NSE EOD, plus BSE bhavcopy redistribution | Adjustment method; MCP counted as a medium or a feed? |
| Intraday | Upstox; Dhan for 5 years | NSE delayed snapshot, or TrueData / Global Datafeeds with exchange approval | Real-time starts around ₹25,50,000/yr |
| Corporate actions | Upstox | BSE corporate actions feed, or NSE corporate data | Mergers and demergers not seen in Upstox |
| Historical index members | None. Synthetic fixtures | NSE Indices, by quote | **Blocked.** Price and depth unknown |
| Delisted shares | None. Synthetic fixtures | Ask NSE, BSE, Accord, Capitaline | **Blocked** for survivorship-free tests |
| Fundamentals | Upstox | NSE or BSE corporate data, or Accord / Capitaline / TrueData by quote | No first-reported values with dates |
| Estimates | None | Unknown. Ask vendors | **Blocked** |
| Earnings calendar | Manual entry from company notices | BSE results calendar, ₹3,00,000/yr | No free API with clear rights |
| Shareholding | Upstox | BSE shareholding EOD, ₹3,00,000/yr, or NSE corporate data | Filing dates |
| FII / DII flows | Upstox from April 2026; SEBI, NSDL and CDSL pages by hand | Ask NSDL, SEBI and NSE | Reuse rights unknown |
| Participant-wise OI | NSE CSV, downloaded by hand for personal use | NSE, by written consent | No licensed product or price found |
| Option chain | Upstox | NSE F&O EOD, or a vendor with exchange approval | Historical chains; Upstox expired data needs Plus |
| Macro | MoSPI API; RBI by hand | Same, once terms are confirmed | Release times and revisions |
| News | Upstox, 7 days | TrueData news or a licensed news API | Rights and archive depth |
| Sector and theme taxonomy | NSE Indices public classification for reference; own theme tags | Own taxonomy, or licensed classification | Right to redistribute the mapping |

### (b) Cheapest combinations for private development

**₹0 per month**

| Source | Covers |
|---|---|
| Upstox Analytics Token | Prices, intraday, fundamentals, shareholding, corporate actions, chain, flows, news |
| MoSPI API or MCP | CPI, WPI, IIP, GDP |
| Manual downloads from NSE, BSE, RBI, SEBI | Spot checks only. No automated collection |
| Synthetic fixtures | Delisted shares, index history, first-reported results |

Conditions: an Upstox account in the founder's name, one user, local storage only. Keep real values out of git, CI, demos and other people's screens. Do not send the data to a hosted AI model until Upstox answers question 2 below. Until then, use a local model or synthetic data.

**Up to ₹5,000 per month**

| Add | Cost before tax | Why |
|---|---|---|
| Dhan Data API | ₹499/month | Second source to cross-check; 5 years of intraday and expired options. Read its terms first |
| BSE bhavcopy, individual use | ₹35,000/year, about ₹2,917/month | Official reference prices. Confirm that this use counts as "individual" |
| **Total** | **about ₹3,416/month** | The BSE fee is annual, so the cash goes out up front |

Start at ₹0. Add Dhan only if 5-year intraday history or expired options are needed. Skip Kite for data.

None of this makes a skill **India-verified** for external users. It only supports private checks.

### (c) First commercial data budget

Uses list prices from [N1] and [B1] only. Before tax. These are planning figures, not quotes.

| Line | Low: one medium, NSE cash market only | Base: web + MCP as two mediums |
|---|---|---|
| NSE capital market EOD | 1,00,000 | 2,00,000 |
| NSE F&O EOD | - | 2,00,000 |
| NSE EOD corporate data | 5,00,000 | 7,50,000 (+50% for a second channel) |
| BSE bhavcopy, redistribution | - | 1,50,000 |
| BSE master file, redistribution | - | 1,50,000 |
| **Total per year** | **₹6,00,000** | **₹14,50,000** |
| Per month | ₹50,000 | about ₹1,20,833 |

Assumptions: the MCP server counts as a second medium for prices and a second channel for corporate data. NSE may instead treat MCP as a feed that needs its own agreement, at an unknown price.

**Not included because no price was found:** index members and index names, delisted shares, estimates, derived-data fees, vendor delivery fees, news, and any AI-use fee. NSE historical trade data (₹1,10,000 per segment) and master data (₹2,15,000) are optional extras.

### (d) Questions to send to vendors

**Everyone**

1. May we store the data? For how long, and must we delete it when the contract ends?
2. May we send the data, or values computed from it, to a third-party AI model such as Claude through its API? Does it matter if the provider does not train on it?
3. May we show AI-written text based on the data to paying users?
4. Is an MCP server that returns data to a user's own AI client display, a feed, an API, or redistribution? What does it cost?
5. Which outputs count as derived data: indicators, ranks, screens, breadth, backtest results? Is there a fee?
6. Do you hold delisted companies, symbol changes and first-reported financials with publication times? From what date?
7. Are prices raw, adjusted or both? Can we get the adjustment factors and their history?
8. Does development before launch need a paid licence? Is there a startup or evaluation licence?

**NSE Data & Analytics**

9. Do a web app and an MCP server count as two mediums, two delivery channels, or a separate feed product?
10. Is screening or backtesting on EOD data non-display use? Its price is not in the 2026-27 file.
11. Can we license participant-wise OI and FII/DII data? At what price?
12. Does "Historical Trade Data" at ₹1,10,000 buy one year of history or full history? Is it daily or tick data?
13. May we publish our own breadth measures without an index licence?

**BSE**

14. Is the February 2025 tariff current?
15. Does an individual building a private, pre-revenue product qualify for the ₹35,000 individual-use price?
16. Does "redistribution" cover API and MCP delivery, or only display?

**NSE Indices**

17. What do historical members and weights cost for NIFTY 50, 500 and Total Market, with effective dates?
18. May we use the four-level industry classification in a paid product?

**Upstox, Dhan, Zerodha, Fyers, Angel One**

19. Is building and testing future commercial software on my own account "private use"?
20. If a user connects their own broker account, may Finbuzz show that user their own market data, on the web and by MCP? Zerodha's support page says no for other platforms.
21. Upstox: when will Business API onboarding reopen? What does Plus cost?

**TrueData, Global Datafeeds, Accord, CMOTS, Capitaline**

22. Please quote for EOD plus fundamentals, corporate actions, results dates and shareholding, for a web app and an MCP server.
23. Does your price include exchange fees and approvals? Who signs with the exchange?

**FMP, Twelve Data**

24. Which Indian exchanges, fields and years do you cover? Do you hold NSE and BSE approval for commercial display?

## 8. What we could not verify

| Item | What happened |
|---|---|
| NSE policy page, data policy, non-display policy, April 2026 EOD tariff | Connection reset, then timeouts. Excerpts only |
| NSE Indices subscription page | Timed out |
| Global Datafeeds, FMP | Returned 403. Not retried |
| Dhan documentation and terms | Returned only an app shell; support pages were readable |
| Angel One SmartAPI docs, FinEdge, CMOTS, RBI DBIE | Pages returned no readable text |
| NSDL FPI Monitor | Connection reset |
| IndianAPI and Fyers API terms | The addresses we tried returned 404 |
| Live behaviour of any API | Not tested. No accounts were used |

## 9. Source register

All checked 2026-12-14. "Excerpt" means a search-engine excerpt, not the full page.

| ID | Source |
|---|---|
| N1 | https://nsearchives.nseindia.com//web/mediaattachment/2026-03/NSE_Pricing_file_-_Domestic_clients_20260309171343.pdf (full read; downloaded with a browser-style user agent) |
| N2 | https://nsearchives.nseindia.com/web/sites/default/files/inline-files/NSE_Data_Sharing%26Usage_Policy.pdf (excerpt) |
| N3 | https://nsearchives.nseindia.com/web/sites/default/files/inline-files/Non_Display_Policy.pdf (excerpt, undated) |
| N4 | https://www.nseindia.com/static/nse-terms-of-use (excerpt) |
| N5 | https://www.nseindia.com/static/nse-copyright (excerpt) |
| N6 | https://www.nseindia.com/static/market-data/corporate-data-subscription (excerpt) |
| N7 | https://www.nseindia.com/all-reports (excerpt; file names seen on NSE's test mirror) |
| B1 | https://www.bseindia.com/downloads1/Information_Products_Pricing_Sheet.pdf (full read, dated February 2025) |
| B2 | https://beta.bseindia.com/static/about/website_policy.html |
| B3 | https://www.mds.deutsche-boerse.com/resource/blob/5361066/4660a3ba7cb0c6bad80c30ff7f195c69/data/2026-06-29_Circular%20PL%2016_1.pdf (excerpt) |
| X1 | https://niftyindices.com/offerings/data-subscription and https://www.nseindia.com/static/nse-indices/index-licensing (excerpts) |
| X2 | https://nsearchives.nseindia.com/web/sites/default/files/inline-files/nse-indices_industry-classification-structure-2023-07.pdf (excerpt) |
| O1 | https://www.amfiindia.com/terms-of-use and https://www.amfiindia.com/net-asset-value |
| O2 | https://github.com/nso-india/esankhyiki-mcp (README) |
| O3 | https://data.rbi.org.in/ (unreadable); DBIE brochure https://dbieold.rbi.org.in/DBIE/doc/Brochure%20on%20DBIE%20-2022%20English.pdf (excerpt) |
| O4 | https://www.sebi.gov.in/statistics/fpi-investment.html |
| O5 | https://www.fpi.nsdl.co.in/web/Reports/ReportsListing.aspx (excerpt) |
| O6 | https://www.cdslindia.com/Publications/ForeignPortInvestor.html |
| U1 | https://upstox.com/developer/api-documentation/api-usage-policy/ |
| U2 | https://upstox.com/developer/api-documentation/rate-limiting/ |
| U3 | https://upstox.com/developer/api-documentation/v3/get-historical-candle-data |
| U4 | https://upstox.com/developer/api-documentation/get-pc-option-chain |
| U5 | https://upstox.com/developer/api-documentation/get-income-statement |
| U6 | https://upstox.com/developer/api-documentation/get-share-holdings and .../get-corporate-actions |
| U7 | https://upstox.com/developer/api-documentation/get-fii-data, .../get-dii-data and .../get-news |
| U8 | https://upstox.com/developer/api-documentation/analytics-token |
| K1 | https://kite.trade/terms |
| K2 | https://kite.trade/docs/connect/v3/historical/ |
| K3 | https://support.zerodha.com/category/trading-and-markets/general-kite/kite-api/articles/can-i-use-historical-and-live-data-taken-from-kite-connect-api-on-other-platforms |
| K4 | https://kite.trade/ (pricing section) |
| K5 | https://kite.trade/docs/connect/v3/exceptions/ |
| H1 | https://dhan.co/support/platforms/dhanhq-api/what-are-the-available-api-subscription-plans-and-how-can-i-subscribe-to-them/ |
| H2 | https://dhan.co/support/platforms/dhanhq-api/what-timeframe-data-is-available-through-dhan-s-historical-data-apis/ |
| H3 | https://docs.dhanhq.co/api/v2/rate-limits (excerpt) |
| A1 | https://smartapi.angelbroking.com/faq and forum posts on https://smartapi.angelone.in/smartapi/forum (excerpts) |
| Z1 | https://fyers.in/products/api/ |
| P1 | https://docs.alpaca.markets/docs/about-market-data-api |
| P2 | https://files.alpaca.markets/disclosures/library/TermsAndConditions.pdf |
| D1 | https://www.truedata.in/products/marketdataapi |
| D2 | https://feedback.truedata.in/knowledge-base/article/historical-data-availability-through-rest-api |
| D3 | https://feedback.truedata.in/knowledge-base/article/requestscalls-limit-via-historical-and-real-time-api |
| D4 | https://www.truedata.in/price |
| G1 | https://globaldatafeeds.in/apis/ and https://globaldatafeeds.in/global-datafeeds-apis/global-datafeeds-apis/pricing-sales/who-can-purchase/ (excerpts) |
| E1 | https://eodhd.com/list-of-stock-markets |
| E2 | https://eodhd.com/financial-apis/terms-conditions |
| E3 | https://eodhd.com/financial-apis/our-data-sources-and-data-partners |
| E4 | https://eodhd.com/pricing, https://eodhd.com/commercial-pricing and https://eodhd.com/financial-apis/exchanges-api-list-of-tickers-and-trading-hours |
| M1 | https://site.financialmodelingprep.com/pricing-plans and https://site.financialmodelingprep.com/terms-of-service (excerpts) |
| M2 | https://site.financialmodelingprep.com/profile/ESABINDIA.NS (excerpt) |
| T1 | https://twelvedata.com/pricing |
| T2 | https://twelvedata.com/pricing-business |
| T3 | https://twelvedata.com/terms |
| T4 | https://twelvedata.com/exchanges/XNSE |
| F1 | https://finnhub.io/terms-of-service |
| F2 | https://finnhub.io/pricing (data in page source) |
| C1 | https://www.accordfintech.com/ |
| C2 | https://www.capitaline.com/ |
| C3 | https://www.bseindia.com/market_data_products.html (excerpt) |
| C4 | https://www.freepublicapis.com/finedge-api (excerpt, third party) |
| I1 | https://indianapi.in/indian-stock-market |
| I2 | https://tapetide.com/compare/best-api-indian-stock-market-data.md (competitor's comparison, checked by them 24 October 2026) |
| Y1 | https://github.com/ranaroussi/yfinance (README) |
