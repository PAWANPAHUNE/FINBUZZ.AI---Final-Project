# Capability coverage

Generated from upstream commit `314ee8b3d4a604d0440cb7c068f694ed18471706`. Do not edit by hand.

**Mapped is not implemented.** A blocked row is not complete.

| Type | Total | mapped | source_preserved | wrapped | runnable | fixture_tested | us_regression_tested | real_data_verified | india_adapted | india_verified | entitlement_allowed | legally_reviewed | commercial_activation | live_approved |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| skill | 81 | 81 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| workflow | 14 | 14 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| skillset | 6 | 6 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| agent | 2 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| command | 2 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| bundle | 4 | 4 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| maintainer | 14 | 14 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

## Upstream tests in an offline sandbox

| Result | Skills |
|---|---|
| passed | 81 |
| failed | 0 |
| none | 0 |

## Blockers (81 records on 56 capabilities)

These are blocker records, not distinct unimplemented skills.
A capability can have several.
Restrictions: 84 capabilities have none,
30 are restricted by the output policy only,
and 9 by an activation gate.
No restriction here is a claim of unrestricted commercial use: data entitlement, user
authorisation and the output policy still apply.
Owner is Claude Code unless the unblock step needs the founder, a provider or counsel.

| Capability | Reason | Unblock step |
|---|---|---|
| `breakout-breadth-analyzer` | Shared _market_calendar.py and session_calendar.py support no XNSE/XBOM venue; correctness of pandas-market-calendars NSE special sessions is unverified. | Finbuzz NSE calendar adapter verified against NSE holiday and special-session circulars. |
| `breakout-breadth-analyzer` | No point-in-time NSE constituent source selected. | Vendor selection and rights approval. |
| `backtest-expert` | Current India cost schedule (STT, stamp duty, exchange charges, GST, DP) as dated versioned rows is not yet compiled. | verify each rate against NSE/BSE circulars and the Indian Stamp Act schedule and record effective dates. |
| `breadth-chart-analyst` | No licensed point-in-time NIFTY 500 constituent and adjusted bar source is selected. | Vendor contract and rights review approved (Phase 0 data decision). |
| `breadth-chart-analyst` | Use and redistribution rights of the TraderMonty CSVs are unconfirmed. | Written licence confirmation, or replace with Finbuzz-generated data. |
| `breakout-trade-planner` | NSE tick-size schedule by price band and current price-band list need verification from an entitled source. | Load dated instrument master from a licensed NSE feed or broker master file and record provenance. |
| `canslim-screener` | No entitled India fundamentals and shareholding source selected; I component has no direct 13F equivalent. | Select licensed fundamentals and shareholding provider; define I-component proxy and calibrate on history. |
| `contrarian-setup-gate` | No validated India crowding indicator; participant OI is only a proxy. | Build and back-test participant-OI crowding detector; record calibration evidence before enabling India symbols. |
| `cot-contrarian-detector` | No validated mapping or calibration from NSE participant OI to a COT-style crowding index. | Backtested proxy definition reviewed and approved by Codex. |
| `cot-contrarian-detector` | Redistribution rights for NSE participant OI data unverified. | Exchange or vendor licence confirmation. |
| `crypto-regime-analyzer` | Commercial-use terms of CoinGecko free API and Binance futures API, and India access to Binance, unverified. | Legal review of provider terms and venue accessibility. |
| `crypto-regime-analyzer` | India VDA tax/TDS treatment not verified. | Compliance confirmation from primary sources (Income Tax Act, CBDT). |
| `dividend-growth-pullback-screener` | No verified Indian corporate-action and dividend feed with redistribution rights. | Select entitled provider for NSE/BSE corporate actions (verify licensing) and record entitlement ID. |
| `downtrend-duration-analyzer` | No survivorship-free NSE history source selected. | Vendor contract covering delisted securities. |
| `earnings-calendar` | No confirmed licensed feed for NSE/BSE board-meeting and results calendars. | Verify exchange data terms or contract a vendor; no undocumented endpoints or scraping. |
| `earnings-trade-analyzer` | Licensed India results calendar with precise filing timestamps not selected. | Source exchange corporate-announcement feed with timestamps under licence. |
| `economic-calendar-fetcher` | Machine-readable RBI/MoSPI release calendar access not verified. | Verify official publication formats and terms; build adapter with fixtures. |
| `fxmacrodata-calendar` | FXMacroData INR coverage, licensing and redistribution rights unknown. | Verify coverage and terms with vendor (verify); otherwise use RBI/MoSPI fallback. |
| `edge-candidate-agent` | External trade-strategy-pipeline repo required by validate_candidate.py is not in the checkout. | Replace with Finbuzz Quant Lab validation or obtain and pin that repo after licence review. |
| `edge-candidate-agent` | Licensed adjusted NSE EOD history with price bands and point-in-time constituents not selected. | Phase 0 data-vendor decision and rights review. |
| `edge-hint-extractor` | Rights to process exchange corporate announcements in an AI product unconfirmed. | verify NSE/BSE announcement terms or licensed vendor rights (Q-1). |
| `exposure-coach` | All eight upstream inputs need India equivalents first. | India artifacts for at least regime, breadth, uptrend and top-risk verified. |
| `exposure-coach` | Exposure percentage advice may be investment advice under SEBI rules. | Regulatory gate decision on posture outputs. |
| `finviz-screener` | SEBI cap-category list and India screen dataset not yet sourced. | Ingest AMFI/SEBI cap classification and licensed fundamentals into the screen table. |
| `ftd-detector` | No agreed definition and source for NIFTY index volume. | Data decision on index volume proxy, validated on history. |
| `ftd-detector` | No XNSE venue in vendored _market_calendar.py. | Finbuzz NSE calendar adapter. |
| `futures-position-sizer` | Lot sizes, ticks and margins must come from dated exchange files; not memorized values. | Ingest NSE F&O contract and SPAN files daily with provenance. |
| `ibd-distribution-day-monitor` | No Indian 3x leveraged ETF; posture policy must be redefined and approved. | Approved India posture policy under the advice gate. |
| `ibd-distribution-day-monitor` | Index volume definition and XNSE calendar missing. | Same data and calendar decisions as ftd-detector. |
| `institutional-flow-tracker` | Entitled source for shareholding patterns, bulk/block deals and MF portfolios not selected. | Licence exchange or vendor ownership datasets and define category mapping. |
| `kanchi-dividend-review-monitor` | No licensed machine-readable feed of NSE/BSE corporate announcements confirmed. | Verify exchange announcement data rights or licensed vendor; no scraping. |
| `kanchi-dividend-sop` | Indian bank/NBFC and REIT/InvIT safety thresholds are regulatory-domain facts not yet sourced. | Specialist review of RBI capital and asset-quality metrics and SEBI REIT/InvIT distribution rules; verify each threshold. |
| `kanchi-dividend-sop` | Event scan relies on Claude WebSearch curation; unattended runs are non-deterministic. | Licensed announcements feed or reviewed manual events file per run. |
| `kanchi-dividend-us-tax-accounting` | India tax rules engine does not exist and requires a qualified tax specialist. | Engage specialist, define versioned rules with effective dates, review sign-off before exposure. |
| `macro-regime-detector` | No licensed Indian credit-spread series and no equal-weight/HY equivalents verified. | Vendor selection for bond and index data, rights review. |
| `macro-regime-detector` | yfinance is not an acceptable production dependency (spec 10.1). | Replace with licensed source. |
| `manifoldbt-backtester` | pip package manifoldbt is unpinned and the engine is under a 'Manifold-BT Engine License' that may forbid commercial resale or hosting. | Counsel review of the engine licence and a pinned, hashed version; else use a Finbuzz-owned engine. |
| `market-breadth-analyzer` | Upstream CSV generator (peak/trough/bearish flags) is outside this repo, so its algorithm is unknown. | Obtain generator source or define and validate a Finbuzz algorithm. |
| `market-breadth-analyzer` | TraderMonty CSV use rights unconfirmed. | Licence confirmation or Finbuzz-generated data only. |
| `market-environment-analysis` | Vendored _market_calendar.py has no XNSE/XBOM venue. | Finbuzz NSE calendar adapter. |
| `market-environment-analysis` | Real-time quote display rights for NSE data unconfirmed (SEBI and exchange redistribution rules). | Vendor/exchange approval or delayed-data policy. |
| `market-news-analyst` | Commercial news search and content licensing for India news unresolved. | News provider selection and rights review. |
| `market-top-detector` | No validated India equivalents for CBOE equity P/C, VIX3M term structure and margin debt. | Proxy definitions backtested on NSE data and approved. |
| `market-top-detector` | Historical-top templates (2000/2007/2018/2022) are US-only. | India episode set built from NIFTY history or comparator disabled for India. |
| `mt5-robot-tester` | Retail FX/CFD trading by Indian residents on offshore platforms is restricted under RBI/FEMA rules. | verify with counsel; restrict to non-India users or offline research. |
| `mt5-robot-tester` | No evidence of a licensed NSE feed inside MT5. | verify vendor support and rights before any India use. |
| `news-reaction-failure-analyzer` | Depends on an India crowding proxy that does not exist yet. | Approved NSE participant-OI proxy (cot-contrarian-detector blocker). |
| `options-strategy-advisor` | Licensed India option-chain data and current expiry/lot rules need verification (weekly expiry rules changed recently). | Verify current SEBI/NSE derivatives framework and licence a chain feed. |
| `options-strategy-advisor` | Strategy recommendations may be regulated advice. | Compliance decision on educational versus advisory mode. |
| `pair-trade-screener` | SLB availability and borrow cost data source not identified. | Identify licensed SLB data or restrict to F&O futures legs. |
| `parabolic-short-trade-planner` | India short-selling rules (intraday square-off, SLB, F&O ban) and SLB data access need legal and data verification. | Compliance review of SEBI short-selling framework and licensed SLB/ban-list feeds. |
| `parabolic-short-trade-planner` | Intraday data and broker inventory integration require approved broker adapter. | Select India broker with paper mode and data entitlement. |
| `pead-screener` | Licensed results calendar with timestamps needed (shared with earnings-trade-analyzer). | Source exchange announcement feed under licence. |
| `portfolio-manager` | Broker API terms for multi-user platforms and data display are unclear. | Written confirmation of broker terms (Kite Connect, Upstox) for multi-tenant read-only holdings access. |
| `portfolio-manager` | HOLD/ADD/TRIM/SELL output is a security-specific opinion. | SEBI research-analyst or advisory gating decision recorded and approved before showing per-security actions. |
| `residual-edge-analyzer` | No licensed India factor library or TRI series selected. | verify NSE Indices TRI data rights or build factors from licensed EOD data. |
| `scenario-analyzer` | Named stock recommendations may be research-analyst activity under SEBI rules. | Counsel answer to Q-2; until then output sector-level only. |
| `scenario-analyzer` | Rights to process licensed news text with an LLM unconfirmed. | verify news vendor AI-processing rights (Q-1). |
| `sector-analyst` | Uptrend rule is documented only as Finviz screener criteria (uptrend-analyzer/references/uptrend_methodology.md:10-25); the generator code is not in this repo and USD filters (price > USD 10, mcap > USD 50M) need INR equivalents. | Finbuzz NSE uptrend generator implemented from that rule with INR filters and validated. |
| `sector-analyst` | No India sector taxonomy chosen. | Taxonomy decision (NSE industry classification or vendor). |
| `skill-idea-miner` | Session logs contain user personal and financial data; mining needs consent and redaction. | Approved consent, redaction and retention policy; privacy review. |
| `skill-idea-miner` | Unattended claude CLI use with subscription credentials is not a permitted product inference path. | Route through API-key authorized inference service. |
| `stanley-druckenmiller-investment` | Four of the five required inputs have no India implementation yet. | Complete India versions of market-breadth-analyzer, uptrend-analyzer, market-top-detector, macro-regime-detector and ftd-detector. |
| `stockbee-20pct-study` | Licensed NSE EOD with price-band history and delisted securities not selected. | Phase 0 data-vendor decision. |
| `stockbee-episodic-pivot-analyzer` | India catalyst taxonomy and announcement feed not yet defined or licensed. | Define taxonomy with Codex research and licence announcement data. |
| `stockbee-exhaustion-hammer-screener` | Surveillance (ASM/GSM) and price-band data source not yet licensed. | Add exchange surveillance and band files to instrument master with dates. |
| `stockbee-momentum-burst-screener` | India trigger thresholds need calibration on point-in-time NSE history. | Run calibration study on licensed bars and store thresholds in India market profile. |
| `theme-detector` | No licensed India theme or industry taxonomy and no ETF-equivalent breadth source chosen. | Select industry classification source and define curated theme map with review. |
| `trade-performance-coach` | Journal and psychology notes are sensitive personal data. | Consent and retention policy approved; data minimization reviewed. |
| `trader-memory-core` | Schema has no tenant, user, account, market, exchange, ISIN, currency or fee fields; additionalProperties false blocks extension in place. | Approve a versioned Finbuzz thesis schema and DB migration with YAML import/export mapping. |
| `trader-memory-core` | Lot sizes and contract specs for NSE F&O must come from an entitled instrument master. | Select and contract an instrument-master provider (verify licensing). |
| `uptrend-analyzer` | Generator code for the uptrend CSVs is not in this repo; only the rule is documented. | Finbuzz NSE generator implemented and validated against hand-checked samples. |
| `uptrend-analyzer` | Point-in-time NSE universe data source not selected. | Vendor selection and rights approval. |
| `us-market-bubble-detector` | India thresholds and indicator mappings have no calibration evidence. | Backtest on Indian episodes (e.g. 2008, 2017-18 small caps, 2021, 2024 SME) reviewed by Codex. |
| `us-market-bubble-detector` | Output recommends profit-taking and short selling, which needs the SEBI advice gate. | Regulatory gate decision on risk-budget and short-selling outputs. |
| `us-stock-analysis` | Ratings and target prices are regulated research-analyst output in India. | Legal review of SEBI RA regulations and disclosures; decide whether Finbuzz offers opinions at all. |
| `us-stock-analysis` | Licensed India fundamentals and filings access not selected. | Select provider and citation pipeline for exchange filings. |
| `value-dividend-screener` | Indian fundamentals vendor (Ind AS, standalone/consolidated) not selected or licensed. | Select entitled fundamentals provider; FMP India coverage to be evaluated, not assumed. |
| `vcp-intraday-entry` | Intraday NSE bar redistribution and alert display rights need verification. | Confirm licence terms for intraday data and alerts with provider and exchange. |
| `us-undervalued-growth-screener` | No entitled Indian consensus estimates source; FMP India coverage unverified. | Evaluate and contract an India estimates provider; record entitlement ID and coverage test. |
| `us-undervalued-growth-screener` | Primary-source underwriting depends on exchange filing access. | Confirm licensed or permitted access to NSE/BSE filings; no undocumented endpoints or scraping. |
