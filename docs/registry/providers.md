# API and dependency registry

Checked 2026-12-14. Full India evidence and rights are in [india-providers.md](../research/india-providers.md).

- **Integration status of every entry: not built.** No accounts, keys or purchases exist for this registry.
- **Tags:** V = read at the provider's own page. S = third-party page or search excerpt. U = unknown.
- **Skills served** come from the baseline register in spec section 13, not from a code audit. Plan section 3 counts 20 skills that require FMP, 3 that recommend it and 11 that can use it.
- **Credentials** are types only. Never store a real key in this file.
- Prices exclude tax.

## 1. Upstream and global data services

| Service | Purpose | Skills or features served | India alternative | Price | Limits | Licence | Credential | Status | Source |
|---|---|---|---|---|---|---|---|---|---|
| FMP | US prices, fundamentals, earnings, calendars, 13F | Most screeners and regime skills, e.g. `canslim-screener`, `vcp-screener`, `ftd-detector`, `earnings-calendar`, `pead-screener`, `institutional-flow-tracker` | Upstox (private); NSE, BSE or a vendor (commercial) | Ultimate $139/month, $99 billed yearly (S). Site returned 403 | U | Display needs a separate agreement (S) | API key | not built | [FMP pricing](https://site.financialmodelingprep.com/pricing-plans), [terms](https://site.financialmodelingprep.com/terms-of-service) |
| FINVIZ Elite | US screening, themes, CSV export | `finviz-screener`, `theme-detector`, `value-dividend-screener`, `dividend-growth-pullback-screener` | Finbuzz's own screener on licensed data | $39.50/month or $299.50/year (V) | U | U | Account / export token | not built | [Elite](https://finviz.com/elite.ashx) |
| Alpaca | US paper and live trading, US market data | `portfolio-manager`, `parabolic-short-trade-planner`, `breakout-trade-planner` templates | Upstox, Dhan, Kite or Fyers adapters | Free; data plan $99/month (V) | 200 or 10,000 calls/min (V) | No republishing without consent (V) | API key pair | not built | [Data plans](https://docs.alpaca.markets/docs/about-market-data-api), [terms](https://files.alpaca.markets/disclosures/library/TermsAndConditions.pdf) |
| yfinance / Yahoo | Prices for regime inputs | `macro-regime-detector` | Upstox (private) | Free | U | Yahoo API "intended for personal use only" (V). Experimental use only | None | not built | [README](https://github.com/ranaroussi/yfinance) |
| SEC EDGAR | US filings and XBRL | `us-undervalued-growth-screener`, US filings evidence | NSE and BSE corporate feeds | Free public access (S). Page returned 403 | 10 requests/s per user (S) | U | None seen; identify the client | not built | [Developer resources](https://www.sec.gov/about/developer-resources) |
| CoinGecko | Crypto prices | `crypto-regime-analyzer` | Same service, INR view | Demo free; paid prices U. Page returned 403 | Demo 100/min, 10,000/month (S) | Demo needs attribution; paid plans include a commercial licence (S) | API key | not built | [Pricing](https://www.coingecko.com/en/api/pricing) |
| Binance | Crypto funding rates | `crypto-regime-analyzer`, optional | Same service; India access U | U | U. Docs page returned no text | U | None or API key | not built | [Docs](https://developers.binance.com/) |
| FXMacroData | Macro release events | `fxmacrodata-calendar` | MoSPI, RBI | Individual $50/month; Business $250/month (V) | 300/min, 1,000,000/month (V) | Customer display needs an add-on from $10/month (V) | API key | not built | [Pricing](https://fxmacrodata.com/pricing) |
| TraderMonty public CSV | US breadth and uptrend | `market-breadth-analyzer`, `uptrend-analyzer` | Own breadth from licensed India prices | Free | U | Data reuse rights U | None | not built | [Breadth repo](https://github.com/tradermonty/market-breadth-analysis) |

## 2. Search and AI services

| Service | Purpose | Features served | India alternative | Price | Limits | Licence | Credential | Status | Source |
|---|---|---|---|---|---|---|---|---|---|
| Firecrawl | Search and page reading | News and research tools. Pick one search provider | Same | Free 1,000 credits/month; paid from $16/month (V) | Search costs 2 credits per 10 results (V) | U. Target sites' terms still apply | API key | not built | [Pricing](https://www.firecrawl.dev/pricing) |
| SpecStream | Search and extraction, MCP | Same | Same | $0.80 per 1,000 pages extracted (V) | U | U | OAuth or API key | not built | [Site](https://specstream.ai/) |
| SearchApi | Search results API | Same | Same | $40 for 10,000 searches (V) | By plan | U | API key | not built | [Pricing](https://www.searchapi.io/pricing) |
| Claude API | Default reasoning model | Agents, scheduled reasoning | Same | Opus 5.5: $8 input, $40 output per million tokens (V) | U | API terms not reviewed here. Data vendors must also allow AI use | API key | not built | [Pricing](https://platform.claude.com/docs/en/about-claude/pricing) |
| OpenAI API | Optional model | Agents | Same | U. No API rates found in the page text | U | U | API key | not built | [Pricing](https://openai.com/api/pricing/) |
| Gemini API | Optional model | Agents, vision | Same | Free and paid tiers exist (V); rates not recorded | U | U | API key | not built | [Pricing](https://ai.google.dev/gemini-api/docs/pricing) |
| Local model | Private or offline reasoning | Useful while vendor AI rights are unknown | Same | Hardware only | Hardware | Per model, U | None | not built | - |
| Claude CLI, Codex, Hermes | Developer tools | `apps` development, upstream packaging. Not a product backend | Same | Account-dependent, U | U | See Plan section 4 for Claude | User login | not built | [Claude Code legal](https://code.claude.com/docs/en/legal-and-compliance) (cited in Plan, not re-read) |

## 3. Backtesting engines

| Service | Purpose | Skills served | India alternative | Price | Limits | Licence | Credential | Status | Source |
|---|---|---|---|---|---|---|---|---|---|
| ManifoldBT | Strategy replay | `manifoldbt-backtester` | Finbuzz's own engine | U | U | Engine licence bars services whose value comes substantially from it (V). User-supplied only | Licence key for some features | not built | [LICENSE-ENGINE](https://github.com/manifoldbt/manifoldbt/blob/master/LICENSE-ENGINE) |
| MetaTrader 5 | Expert Advisor tests | `mt5-robot-tester` | Finbuzz's own engine | U | Needs a Windows worker | U | Local terminal login | not built | [Python docs](https://www.mql5.com/en/docs/python_metatrader5) |

## 4. Platform infrastructure

Not researched in this pass. Every price, limit and licence here is **U** until the hosting decision is made.

| Service | Purpose | Features served | India note | Price, limits, licence | Credential | Status | Source |
|---|---|---|---|---|---|---|---|
| Google OAuth | Sign-in | Web and MCP identity | No mailbox access needed | U | OAuth client | not built | Spec section 9 |
| Object storage | Reports and artifacts | Exports, run evidence | Mumbai region planned | U | Cloud role | not built | Spec section 9 |
| Queue / durable jobs | Schedules and retries | Automations | Temporal or DBOS, chosen by test | U | Service credential | not built | Plan section 5 |
| KMS / secret store | User keys and tokens | BYOK | Mumbai region planned | U | Cloud role | not built | Spec section 9 |

## 5. Indian exchanges and official data

| Service | Purpose | Skills or features served | Price (₹/year) | Limits | Licence | Credential | Status | Source |
|---|---|---|---|---|---|---|---|---|
| NSE Data & Analytics | Licensed NSE prices and corporate data | India versions of all price, breadth, screening and earnings skills | EOD 1,00,000 per segment per medium; corporate EOD 5,00,000 (V) | Extra channel +50% (V) | Agreement. Client feeds need written consent (V) | Contract | not built | [2026-27 price file](https://nsearchives.nseindia.com//web/mediaattachment/2026-03/NSE_Pricing_file_-_Domestic_clients_20260309171343.pdf) |
| BSE information products | Licensed BSE prices, filings, results calendar, shareholding | Same, plus `earnings-calendar`, `institutional-flow-tracker` | Bhavcopy 35,000 individual or 1,50,000 redistribution; results calendar 3,00,000 (V, Feb 2025) | Per location or entity on some products | Agreement | Contract | not built | [Tariff](https://www.bseindia.com/downloads1/Information_Products_Pricing_Sheet.pdf) |
| NSE Indices | Index values, members, weights | Breadth, benchmarks, point-in-time universes | U | U | Licence needed (S) | Contract | not built | [Data subscription](https://niftyindices.com/offerings/data-subscription) |
| NSE and BSE websites | Manual reference | Spot checks, participant-wise OI | Free | No automated collection on NSE (S) | Personal, non-commercial (BSE V, NSE S) | None | not built | [BSE policy](https://beta.bseindia.com/static/about/website_policy.html), [NSE terms](https://www.nseindia.com/static/nse-terms-of-use) |
| MoSPI API and MCP | CPI, WPI, IIP, GDP, jobs | `economic-calendar-fetcher`, `macro-regime-detector` | No price stated | U | Code MIT (V); data terms U | None mentioned | not built | [Official repo](https://github.com/nso-india/esankhyiki-mcp) |
| RBI DBIE | Rates, FX, banking, macro | Same | U | U | U | U | not built | [DBIE](https://data.rbi.org.in/) |
| SEBI, NSDL, CDSL | FPI flows | `institutional-flow-tracker` | Public pages | U | U | None | not built | [SEBI FPI](https://www.sebi.gov.in/statistics/fpi-investment.html) |
| AMFI | Mutual fund NAV | Portfolio features | Free | No storing a significant portion (V) | Personal, non-commercial (V) | None | not built | [Terms](https://www.amfiindia.com/terms-of-use) |

## 6. Indian brokers

Purpose: private development data, a user's own account, and later execution. Live trading stays off.

| Service | Skills or features served | Price | Limits | Data licence | Credential | Status | Source |
|---|---|---|---|---|---|---|---|
| Upstox | First choice for private India data; `portfolio-manager`, `options-strategy-advisor` | Free; Plus price U (V) | 50/s, 500/min, 2,000 per 30 min (V) | Own private use only. No display or redistribution (V) | OAuth, or 1-year read-only Analytics Token | not built | [Usage policy](https://upstox.com/developer/api-documentation/api-usage-policy/) |
| Zerodha Kite Connect | `portfolio-manager`, execution. Not a data source | Personal free; Connect ₹500/month (V) | Historical 3/s, quotes 1/s, orders 10/s (V) | No databases, public display or mock trading apps (V) | API key and daily token | not built | [Terms](https://kite.trade/terms) |
| Dhan | Second private data source; expired options | Trading free; Data API ₹499 + GST/month (V) | Data 5/s, 1,00,000/day (S) | U | Access token | not built | [Plans](https://dhan.co/support/platforms/dhanhq-api/what-are-the-available-api-subscription-plans-and-how-can-i-subscribe-to-them/) |
| Angel One SmartAPI | Optional broker adapter | Free (S) | Candles 3/s, 500/min (S) | No redistribution (S) | U | not built | [FAQ](https://smartapi.angelbroking.com/faq) |
| Fyers | Optional broker adapter | Free; Prime price U (V) | Standard 5/s, 5,000/day (V) | U | App ID and secret | not built | [API page](https://fyers.in/products/api/) |

## 7. Vendors considered for India

| Service | Purpose | Price | Limits | Licence | Credential | Status | Source |
|---|---|---|---|---|---|---|---|
| TrueData | Prices, chain, corporate data, news | API price not published (V) | Minute bars 10/s, 600/min (V, article may be old) | Own use. Exchange approval needed for more (V) | Account login | not built | [API page](https://www.truedata.in/products/marketdataapi) |
| Global Datafeeds | Prices, chain, fundamentals | U. Site returned 403 | U | Personal use; commercial needs exchange agreements (S) | U | not built | [APIs](https://globaldatafeeds.in/apis/) |
| Accord Fintech | Company data and prices feed | By enquiry | U | U | Contract | not built | [Site](https://www.accordfintech.com/) |
| Capitaline | Company database | U | U | U | Contract | not built | [Site](https://www.capitaline.com/) |
| CMOTS | Company data | U | U | U | Contract | not built | [Site](https://www.cmots.com/) (no readable text) |
| FinEdge | Fundamentals API | U | U | U | U | not built | [Site](https://finedgeapi.com/) (no readable text) |
| IndianAPI | Prices and fundamentals | Free to ₹3,999/month (S) | 500 to 1,00,000 calls/month (S) | U. Data source not stated | API key | not built | [API page](https://indianapi.in/indian-stock-market) |
| Tapetide | Fundamentals with claimed availability dates | Pro+ ₹1,499/month (V) | 2,500 calls/day (V) | Personal; Enterprise to publish (V) | U | not built | [Comparison page](https://tapetide.com/compare/best-api-indian-stock-market-data.md) |
| Twelve Data | Global EOD, including NSE | Personal from $29; business from $149/month (V) | By credits | Grow is view-only. Non-US commercial display needs approval (V) | API key | not built | [Pricing](https://twelvedata.com/pricing), [business](https://twelvedata.com/pricing-business) |
| Finnhub | Global data, lists NSE and BSE | U. Billing period not shown | 30 calls/s cap (V) | Personal. No sharing of data or derived results (V) | API key | not built | [Terms](https://finnhub.io/terms-of-service) |
| EODHD | Global EOD. **No Indian exchange listed** | $19.99 to $99.99/month personal (V) | 1,00,000 calls/day (V) | Personal plans: no display or redistribution (V) | API key | not built | [Exchange list](https://eodhd.com/list-of-stock-markets) |

## 8. Rules for the adapters

1. Every provider record carries its rights: store, display, derive, use with AI, redistribute.
2. **Unknown means blocked**, not allowed.
3. Upstox data is tagged single-user and private. It must never reach CI, shared caches, demos or other tenants.
4. Kite data must never feed paper trading or the historical store.
5. Re-check prices and terms before any purchase or launch.
