# India parity design

One entry per upstream skill and workflow. Generated from `docs/coverage/skills/`.
Provider endpoints, rights and prices are in [india-providers.md](india-providers.md),
checked 2026-12-14. These are designs. Nothing here is built or verified.

## Summary

| Skill | India status | Integration | Difficulty |
|---|---|---|---|
| breakout-breadth-analyzer | adaptable | wrap_with_adapter | 3 |
| quant-method-selector | market_neutral | overlay_needed | 2 |
| relative-strength-ranker | adaptable | wrap_with_adapter | 2 |
| exit-manager | adaptable | overlay_needed | 2 |
| volatility-target-sizer | market_neutral | wrap_with_adapter | 1 |
| backtest-expert | adaptable | overlay_needed | 2 |
| breadth-chart-analyst | equivalent_needed | wrap_with_adapter | 3 |
| breakout-trade-planner | adaptable | overlay_needed | 3 |
| canslim-screener | equivalent_needed | reimplement | 4 |
| contrarian-setup-gate | proxy_only | wrap_with_adapter | 2 |
| cot-contrarian-detector | proxy_only | overlay_needed | 4 |
| crypto-regime-analyzer | market_neutral | wrap_as_is | 2 |
| data-quality-checker | adaptable | wrap_with_adapter | 2 |
| dividend-growth-pullback-screener | adaptable | reimplement | 3 |
| dividend-growth-ranker | adaptable | wrap_with_adapter | 3 |
| downtrend-duration-analyzer | adaptable | wrap_with_adapter | 3 |
| drawdown-circuit-breaker | adaptable | overlay_needed | 2 |
| dual-axis-skill-reviewer | market_neutral | wrap_with_adapter | 2 |
| earnings-calendar | equivalent_needed | reimplement | 3 |
| earnings-trade-analyzer | adaptable | overlay_needed | 3 |
| economic-calendar-fetcher | equivalent_needed | wrap_with_adapter | 3 |
| fxmacrodata-calendar | equivalent_needed | wrap_with_adapter | 2 |
| edge-candidate-agent | adaptable | wrap_with_adapter | 4 |
| edge-concept-synthesizer | market_neutral | wrap_with_adapter | 2 |
| edge-hint-extractor | adaptable | wrap_with_adapter | 2 |
| edge-pipeline-orchestrator | market_neutral | reimplement | 3 |
| edge-signal-aggregator | adaptable | wrap_with_adapter | 3 |
| edge-strategy-designer | adaptable | wrap_with_adapter | 2 |
| edge-strategy-reviewer | market_neutral | overlay_needed | 2 |
| exposure-coach | equivalent_needed | overlay_needed | 4 |
| finviz-screener | equivalent_needed | reimplement | 3 |
| ftd-detector | adaptable | wrap_with_adapter | 3 |
| futures-position-sizer | adaptable | overlay_needed | 3 |
| ibd-distribution-day-monitor | adaptable | wrap_with_adapter | 3 |
| institutional-flow-tracker | equivalent_needed | reimplement | 4 |
| kanchi-dividend-review-monitor | adaptable | wrap_with_adapter | 3 |
| kanchi-dividend-sop | adaptable | wrap_with_adapter | 4 |
| kanchi-dividend-us-tax-accounting | not_applicable | wrap_as_is | 1 |
| macro-regime-detector | equivalent_needed | reimplement | 4 |
| manifoldbt-backtester | adaptable | wrap_with_adapter | 3 |
| market-breadth-analyzer | adaptable | wrap_with_adapter | 3 |
| market-environment-analysis | equivalent_needed | overlay_needed | 3 |
| market-news-analyst | equivalent_needed | overlay_needed | 2 |
| market-top-detector | equivalent_needed | reimplement | 5 |
| mt5-robot-tester | not_applicable | wrap_as_is | 4 |
| news-reaction-failure-analyzer | proxy_only | wrap_with_adapter | 3 |
| options-strategy-advisor | adaptable | wrap_with_adapter | 3 |
| pair-trade-screener | adaptable | overlay_needed | 4 |
| parabolic-short-trade-planner | equivalent_needed | reimplement | 5 |
| pead-screener | adaptable | overlay_needed | 3 |
| portfolio-manager | equivalent_needed | overlay_needed | 4 |
| position-sizer | adaptable | wrap_with_adapter | 2 |
| pre-trade-discipline-gate | market_neutral | wrap_with_adapter | 2 |
| residual-edge-analyzer | adaptable | wrap_with_adapter | 2 |
| scenario-analyzer | equivalent_needed | overlay_needed | 3 |
| sector-analyst | equivalent_needed | wrap_with_adapter | 3 |
| signal-postmortem | adaptable | wrap_with_adapter | 3 |
| skill-designer | market_neutral | wrap_with_adapter | 1 |
| skill-idea-miner | market_neutral | reimplement | 3 |
| skill-integration-tester | market_neutral | reimplement | 2 |
| stanley-druckenmiller-investment | equivalent_needed | wrap_with_adapter | 4 |
| stockbee-20pct-study | adaptable | wrap_with_adapter | 3 |
| stockbee-episodic-pivot-analyzer | adaptable | overlay_needed | 3 |
| stockbee-exhaustion-hammer-screener | adaptable | overlay_needed | 3 |
| stockbee-momentum-burst-screener | adaptable | overlay_needed | 3 |
| stockbee-setup-fluency-trainer | adaptable | wrap_with_adapter | 3 |
| strategy-pivot-designer | market_neutral | wrap_with_adapter | 2 |
| technical-analyst | adaptable | wrap_with_adapter | 3 |
| theme-detector | equivalent_needed | reimplement | 5 |
| trade-hypothesis-ideator | adaptable | wrap_with_adapter | 3 |
| trade-performance-coach | market_neutral | wrap_with_adapter | 2 |
| trader-memory-core | adaptable | reimplement | 4 |
| trading-skills-navigator | adaptable | wrap_with_adapter | 2 |
| uptrend-analyzer | adaptable | wrap_with_adapter | 3 |
| us-market-bubble-detector | equivalent_needed | reimplement | 4 |
| us-stock-analysis | equivalent_needed | reimplement | 4 |
| value-dividend-screener | adaptable | reimplement | 3 |
| vcp-screener | adaptable | wrap_with_adapter | 3 |
| vcp-intraday-entry | adaptable | overlay_needed | 3 |
| weekly-performance-digest | adaptable | reimplement | 2 |
| us-undervalued-growth-screener | equivalent_needed | reimplement | 5 |

## Workflows

| Workflow | India change |
|---|---|
| core-portfolio-weekly | Replace Alpaca positions with read-only Zerodha/Upstox holdings adapters or a CDSL/NSDL CAS or broker CSV import in INR; reconcile T+1 settlement, pledged and corporate-action adjusted quantities; drop the US tax and US value-dividend optional skills in favour of an India tax engine; dividend checks use Indian record dates and TDS. |
| earnings-weekly | Earnings calendar from exchange board-meeting intimations and results filings with disclosure timestamps (many results land after 15:30 IST or during market hours); PEAD and earnings reaction recalibrated for price bands; keep circuit-breaker and pre-trade discipline gates; position sizing in whole shares with India costs. |
| kanchi-dividend-weekly | Dividend history and record dates from exchange corporate-action data; Kanchi SOP yield and growth thresholds recalibrated to lower Indian yields; replace kanchi-dividend-us-tax-accounting (step 4) with an India dividend tax note (slab-rate taxation, TDS) after verify; holdings from the India core-portfolio snapshot. |
| market-regime-daily | Rebuild breadth on a point-in-time NIFTY 500 universe, sector uptrend on NSE sector indices, top detection on NIFTY 50; keep exposure_decision as a typed contract because four other workflows gate on it; IST session calendar and NSE holidays. |
| monthly-performance-review | Aggregate P&L in INR net of the versioned India cost table, with STCG/LTCG holding-period tags; logic otherwise market-neutral. |
| multi-asset-opportunity-daily | Macro regime from RBI policy, G-sec curve, INR, crude and CPI; themes on NSE sector taxonomy; commodity exposure via MCX or gold/silver ETFs; FX limited to research and exchange-traded INR pairs (verify RBI permissibility); options expressions only on NSE F&O-eligible underlyings with lot sizes. |
| portfolio-holdings-review | Accept broker holdings exports or CAS in INR with ISIN, quantity and average cost; allocation by NSE sector taxonomy and market-cap buckets (SEBI large/mid/small classification). |
| shapiro-contrarian | No India equivalent of CFTC COT. Use NSE participant-wise open interest (FII/DII/Pro/Client) as a proxy only, labelled lagged and aggregate; MCX positioning data availability verify; futures sizing on NSE/MCX lot sizes and SPAN plus exposure margins. |
| stockbee-20pct-study-daily | Run stockbee-20pct-study on licensed NSE EOD with price-band and circuit-lock fields; cohort by band; catalysts from exchange announcements; survivorship flag unless delisted names included. |
| stockbee-ep-daily | Episodic pivots on results and exchange announcements; gaps capped by price bands and the 09:00-09:15 IST pre-open call auction sets the open; keep circuit-breaker and discipline gates; momentum-burst thresholds recalibrated. |
| stockbee-fluency-loop | Model book from NSE charts and outcomes; otherwise market-neutral training loop. |
| strategy-research-pipeline | Run edge-candidate-agent and edge-hint-extractor on an NSE parquet with IST session dates and market-tagged artifacts; replace the summary-metric backtest-expert step with a Finbuzz Quant Lab backtest using India costs, price-band fills and OOS splits. |
| swing-opportunity-daily | VCP, CANSLIM, momentum-burst and exhaustion screeners on NSE with INR turnover floors; finviz-screener has no India equivalent; sizing in whole shares with India costs; T+1 and circuit-lock aware trade plans. |
| trade-memory-loop | INR P&L net of India costs and tax tags; otherwise market-neutral. |

## Skills

### breakout-breadth-analyzer

Measure breakout breadth and forward breakout success rates across a universe from daily bars, with cost-aware 5-day outcomes.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep the event and rate algorithm. Replace venue with an XNSE calendar adapter, universe with point-in-time NIFTY 500 / NSE eligible list, filters with INR thresholds, and cost with STT, stamp duty, GST, exchange and SEBI fees plus slippage. Treat circuit-locked next-open bars as unfillable. Re-validate horizons and thresholds on Indian history. |
| Data and fields | Adjusted NSE/BSE EOD bars with corporate actions, point-in-time index membership, NSE trading calendar incl. special sessions, circuit-limit flags. |
| Integration | wrap_with_adapter, difficulty 3 of 5 |
| Output class | calculation |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| index_constituents | None, synthetic fixtures | NSE Indices, by quote | Blocked. Historical membership price and depth unknown |

Tests:
- Daily bars plus NSE calendar containing a Muhurat session -> calendar accepted by the XNSE adapter and the session counted once
- Breakout whose next-open bar is upper-circuit locked -> event excluded from fill statistics with a reason
- Universe snapshot older than 90 days -> staleness warning emitted (upstream applies the last snapshot forever)
- Round-trip cost model with Indian charges -> net 5-day return lower than gross by the configured INR cost

Blockers:
- Shared _market_calendar.py and session_calendar.py support no XNSE/XBOM venue; correctness of pandas-market-calendars NSE special sessions is unverified.
- No point-in-time NSE constituent source selected.

### quant-method-selector

LLM advisory skill that picks statistical or ML methods for a research question and writes a quant-research-plan/v1 JSON plan (consult, plan, review, handoff modes); it has no production code.

|  |  |
|---|---|
| Status | market_neutral |
| Method | Method cards and validation protocol are market-neutral and stay. Make clock.timezone 'Asia/Kolkata', require exchange calendar id, cost table version, price-band censoring treatment and point-in-time universe id in the plan, and validate plans against a Finbuzz JSON Schema (none is bundled). |
| Data and fields | None beyond plan metadata; references to India calendar, cost table and universe snapshots. |
| Integration | overlay_needed, difficulty 2 of 5 |
| Output class | commentary |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| user_input | Entered or uploaded by the user | Same | Validation only |
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- Plan for NSE daily momentum with timezone null -> Finbuzz schema validation fails
- Plan proposing random K-fold CV on daily returns -> reviewer flags leakage and requires purged/embargoed or walk-forward splits

### relative-strength-ranker

Ranks a point-in-time price snapshot by weighted 3/6/9/12-month excess return versus a benchmark and emits true cross-sectional percentiles.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep rank_rs.py math unchanged (weights 40/20/20/20, 253 bars, midrank percentile, benchmark-defined calendar, rank_rs.py:23-29). Replace fetcher with an India snapshot builder: point-in-time NIFTY 500 universe, corporate-action-adjusted or total-return closes, NIFTY 500 TRI benchmark, IST completion after 15:30 plus vendor EOD lag. Patch symbol regex to admit '&'. |
| Data and fields | Adjusted daily closes for 253+ NSE sessions, constituent history, NIFTY TRI series, NSE trading calendar. |
| Integration | wrap_with_adapter, difficulty 2 of 5 |
| Output class | calculation |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| index_constituents | None, synthetic fixtures | NSE Indices, by quote | Blocked. Historical membership price and depth unknown |
| corporate_actions | Upstox | BSE corporate actions feed, or NSE corporate data | Mergers and demergers not seen in Upstox |

Tests:
- Snapshot containing M&M and BAJAJ-AUTO ranks successfully; neither raises InputError.
- Stock suspended for 3 sessions -> excluded with reason missing_benchmark_sessions, not silently forward-filled.
- Synthetic 3 stocks with known returns -> percentiles 0, 50, 100 exactly.

### exit-manager

Evaluates open positions against profile-based stop, target, trailing-stop, timeout, breadth-regime and cooldown rules and recommends HOLD or SELL actions.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep rule engine. Feed an India position snapshot with entry and highest price adjusted for bonus/split/dividend, current price from completed bar or quote, calendar in NSE sessions for timeouts. Mark exits not executable when the stock is locked at lower circuit; account for T+1 settlement and BTST limits. Recalibrate profile percentages on NSE volatility. |
| Data and fields | Broker holdings and positions, corporate actions, NSE quotes or EOD bars, price-band status, NSE calendar. |
| Integration | overlay_needed, difficulty 2 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| user_input | Entered or uploaded by the user | Same | Validation only |
| quotes | Upstox | NSE delayed or real-time licence | No affordable licensed real-time display |

Tests:
- Position bought before a 1:1 bonus -> entry and highest halved before stop check; no false stop.
- Stop hit while stock locked at lower circuit -> SELL flagged not_executable with reason.
- Timeout 10 days counts NSE sessions, skipping exchange holidays.

### volatility-target-sizer

Computes a volatility-targeted portfolio or single-asset weight from a price CSV with cap, no-trade band, optional trend multiplier and next-open trade quantity rounded toward zero.

|  |  |
|---|---|
| Status | market_neutral |
| Method | Keep core math unchanged (sample stdev x sqrt(P), cap before band, band tolerance, toward-zero quantity). India adapter supplies adjusted NSE closes as CSV, a periods-per-year value from the NSE session count, gap check against the NSE calendar, INR equity, and lot-size rounding for F&O or ETF units. Leverage cap above 1 only with an approved margin product. |
| Data and fields | Adjusted daily closes (NIFTY BeES, NIFTY index, stocks), NSE calendar, INR equity, lot sizes where relevant. |
| Integration | wrap_with_adapter, difficulty 1 of 5 |
| Output class | calculation |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| user_input | Entered or uploaded by the user | Same | Validation only |

Tests:
- Golden fixture reproduced with NIFTY CSV -> identical arithmetic to upstream parity tests.
- Gap across Diwali holiday -> no warning when the NSE calendar is supplied; warning for a 7-day data hole.
- Target weight change 0.30 vs current 0.10 with 10,00,000 INR and price 250 -> BUY 800 units, rounded toward zero.

### backtest-expert

Score a strategy from eight self-reported summary metrics into a 0-100 robustness rating with red flags and a Deploy/Refine/Abandon style verdict; it never sees prices or trades.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep the scoring shell and red-flag logic. Replace the self-declared slippage boolean with a computed net-of-cost check against a dated, versioned India cost table (brokerage, STT by product and side, exchange transaction charges, SEBI fee, stamp duty on buy side, GST on charges, DP charge on delivery sells). Add India gates: OOS/walk-forward evidence, survivorship flag, price-band (circuit) censoring count, T+1 delivery and no overnight cash shorting. Recalibrate years-tested for shorter clean NSE histories and newer listings. |
| Data and fields | Trade list or equity curve from the Finbuzz backtester (not summary numbers), India cost table version id, instrument price-band history, universe snapshot id. |
| Integration | overlay_needed, difficulty 2 of 5 |
| Output class | calculation |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| user_input | Entered or uploaded by the user | Same | Validation only |
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- win_rate 55, avg_win 2.0%, avg_loss 1.5%, 250 trades, net of a delivery cost table costing ~0.25% round trip -> expectancy shrinks and the score falls versus gross; report records the cost table version
- --slippage-tested set but no cost table version supplied -> Finbuzz wrapper refuses the execution-realism points
- Backtest with 40 of 250 entries on upper-circuit-locked bars -> red flag 'unfillable entries' and verdict at most Refine

Blockers:
- Current India cost schedule (STT, stamp duty, exchange charges, GST, DP) as dated versioned rows is not yet compiled.

### breadth-chart-analyst

Assess S&P 500 breadth (200MA/8MA breadth index and uptrend ratio) from TraderMonty CSVs, with optional chart-image reading, and write a positioning report.

|  |  |
|---|---|
| Status | equivalent_needed |
| Method | Keep the CSV-reading and threshold logic shape. Replace the TraderMonty CSVs with Finbuzz-generated point-in-time NIFTY 500 (and NIFTY 50) breadth series using a fixed denominator, minimum history and missing-bar rule. Re-estimate every band (60/50/40, 73/23, 37/9.7) on Indian history. Use the chart path only for Finbuzz-rendered charts with Indian labels, and validate the vision reading against the numeric series. |
| Data and fields | Adjusted NSE EOD bars for NIFTY 500 constituents with point-in-time index membership (licensed vendor, e.g. Global Datafeeds or TrueData, under evaluation); Finbuzz-computed breadth CSV in the upstream schema. |
| Integration | wrap_with_adapter, difficulty 3 of 5 |
| Output class | commentary |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| breadth_csv | Computed by Finbuzz from end-of-day prices and an index universe | Same, from licensed data | Inherits the price and constituent gaps |
| chart_image | Image supplied by the user, or a chart drawn from our own data | Same | Vision model accuracy on Indian charts is untested |

Tests:
- Synthetic NIFTY 500 breadth CSV with latest 200MA breadth 0.35 -> report classifies below the recalibrated low band and labels the universe NIFTY 500, not S&P 500
- CSV whose last row is 10 NSE sessions old -> run refuses or flags stale data (upstream has no freshness check)
- Chart image with Indian labels vs numeric CSV differing by more than 5 points -> numeric value wins and the mismatch is reported

Blockers:
- No licensed point-in-time NIFTY 500 constituent and adjusted bar source is selected.
- Use and redistribution rights of the TraderMonty CSVs are unconfirmed.

### breakout-trade-planner

Turns vcp-screener JSON into sized breakout plans with entry, stop, target, portfolio-heat and sector caps, and emits Alpaca-shaped bracket order templates.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep VCP gate logic, R-multiple math, heat and sector caps. Replace tick table with instrument-master tick by segment, replace bracket templates with a broker-neutral order-preview schema (entry plus separate SL and target or broker OCO/GTT), switch session to XNSE 09:15-15:30 IST, add price-band check on entry, stop and target, add worst-case charges (brokerage, STT, GST, stamp, exchange, SEBI) to risk. Recalibrate chase and stop buffers on NSE volatility. |
| Data and fields | vcp-screener output built from NSE bars; instrument master (ISIN, tick, lot, price band, series EQ/BE); charges schedule; INR account size; current exposure in INR. |
| Integration | overlay_needed, difficulty 3 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |
| user_input | Entered or uploaded by the user | Same | Validation only |

Tests:
- RELIANCE candidate, pivot 2950.05, tick 0.05 -> entry, stop and target all on 0.05 grid; no 0.01 values.
- Target above today's upper price band -> plan flags target_outside_band and caps or rejects rather than emitting an unfillable order.
- Account 10,00,000 INR, risk 0.5% -> total risk including charges <= 5,000 INR.
- Missing --current-exposure-json path -> fails closed instead of assuming zero exposure.

Blockers:
- NSE tick-size schedule by price band and current price-band list need verification from an entitled source.

### canslim-screener

Scores a stock universe on O'Neil CANSLIM components (C, A, N, S, L, I, M) from FMP fundamentals and prices plus FINVIZ-scraped ownership, and ranks candidates.

|  |  |
|---|---|
| Status | equivalent_needed |
| Method | Keep component formulas and weights (C15 A20 N15 S15 L20 I10 M5, scripts/scorer.py:47-55). Replace universe with point-in-time NIFTY 500, benchmark with NIFTY 50/500 TRI, VIX with India VIX (recalibrate tiers). Replace I component with quarterly shareholding (FII/FPI, MF, DII %, promoter pledge) since holder counts are not comparable to 13F. Use Ind AS consolidated quarterly EPS adjusted for bonus/split, dated by period end not list position. Never scrape FINVIZ. |
| Data and fields | Quarterly and annual consolidated results (Ind AS), share counts, corporate actions, NSE EOD bars, NIFTY 500 constituents history, India VIX, quarterly shareholding pattern by category. |
| Integration | reimplement, difficulty 4 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| fundamentals | Upstox | NSE or BSE corporate data, or a vendor by quote | No first-reported values with publication dates |
| ownership | Upstox shareholding | BSE shareholding feed, or NSE corporate data | Quarterly only, so not a 13F equivalent. Filing dates needed |
| index_constituents | None, synthetic fixtures | NSE Indices, by quote | Blocked. Historical membership price and depth unknown |
| macro | MoSPI API; RBI downloads by hand | Same sources once terms are confirmed | Release times and revisions |

Tests:
- Company with only standalone filing for one quarter -> C score flagged data_gap; never compares consolidated with standalone.
- 1:1 bonus in the comparison window -> EPS growth computed on adjusted shares, not halved.
- India VIX 28 with NIFTY below 50-EMA -> M component low and composite warns; tier thresholds come from India calibration file.
- Symbol M&M processed end to end without being rejected or rewritten.

Blockers:
- No entitled India fundamentals and shareholding source selected; I component has no direct 13F equivalent.

### contrarian-setup-gate

Fail-closed gate that combines COT crowding, news-reaction failure and weekly price-action reports in strict sequence into a setup status, emitting READY_FOR_PLAN with entry trigger and invalidation level.

|  |  |
|---|---|
| Status | proxy_only |
| Method | Keep the state machine unchanged; it is market neutral given inputs. For Indian instruments the crowding input must come from a calibrated proxy (NSE participant-wise OI) with its own detector and schema; if the proxy is unavailable the gate must stay INSUFFICIENT_EVIDENCE. Freshness limits re-checked against IST dates and NSE calendar. Global contracts continue to use COT. |
| Data and fields | Crowding report for the instrument (COT for global, calibrated participant OI proxy for NSE index futures), news-failure report, weekly price-action report, as-of date in IST. |
| Integration | wrap_with_adapter, difficulty 2 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- NIFTY with no crowding proxy report -> INSUFFICIENT_EVIDENCE, reason detector_unreadable.
- C CONFIRMED, N NOT_CONFIRMED, P INVALID -> REJECTED (pinned precedence).
- Detector data_date 11 days old with default 10 -> INSUFFICIENT_EVIDENCE detector_json_stale.

Blockers:
- No validated India crowding indicator; participant OI is only a proxy.

### cot-contrarian-detector

Screen CFTC Commitments of Traders data for crowded speculative positioning (COT index extremes) as step 1 of a Shapiro contrarian process.

|  |  |
|---|---|
| Status | proxy_only |
| Method | Keep the CFTC screen unchanged for global futures. Build a separate India proxy from NSE participant-wise open interest (Client, DII, FII, Pro) in index futures and options. It is daily, exchange-aggregate and by product class, not per contract, and its categories differ from CFTC, so calibrate its own lookback and thresholds and never label it COT. |
| Data and fields | CFTC via FMP (global); NSE participant-wise OI daily reports (rights for redistribution unverified). |
| Integration | overlay_needed, difficulty 4 of 5 |
| Output class | calculation |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| futures_positioning | NSE participant-wise open interest, downloaded by hand for personal use | NSE, by written consent | No licensed product or price found |

Tests:
- Synthetic NSE participant OI with FII net index-futures long at the 95th percentile of its 3-year range -> proxy flags crowded-long, labelled NSE participant OI proxy
- --as-of a Wednesday with a CFTC report dated the previous Tuesday -> report excluded because it is released Friday (fixes look-ahead)
- Row with long present and short missing -> row rejected, not treated as 0

Blockers:
- No validated mapping or calibration from NSE participant OI to a COT-style crowding index.
- Redistribution rights for NSE participant OI data unverified.

### crypto-regime-analyzer

Score the global crypto market regime (BTC trend, alt breadth, dominance, funding, drawdown, momentum) into a 0-100 composite.

|  |  |
|---|---|
| Status | market_neutral |
| Method | Market neutral: keep the USD global model unchanged. Add optional INR display conversion with a stated USDINR source and timestamp, and label venue. Do not present it as Indian market data; India VDA tax/TDS treatment and venue access must be shown as context, to be verified by compliance. |
| Data and fields | CoinGecko and Binance public endpoints (terms unverified for commercial use); USDINR reference rate (RBI or vendor) for display. |
| Integration | wrap_as_is, difficulty 2 of 5 |
| Output class | commentary |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| crypto | CoinGecko and Binance public endpoints | Paid CoinGecko plan; exchange terms per venue | India access, tax and data terms need review |

Tests:
- Fixture --input-json with USDINR 83.0 -> INR display values equal USD x 83.0 and composite score unchanged
- Funding fixture with a 4h-interval contract -> annualisation uses 4h, not the hard-coded 8h
- Dominance history missing one day of 31 -> component marked unavailable with reason and composite reweighted per fail-closed rule

Blockers:
- Commercial-use terms of CoinGecko free API and Binance futures API, and India access to Binance, unverified.
- India VDA tax/TDS treatment not verified.

### data-quality-checker

Two offline checkers: an advisory markdown linter for price scale, notation, date/weekday, allocation and unit errors, and a blocking structural gate for point-in-time equity research panels.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep both modes; panel gate is market neutral (declared calendar, adjustment basis, delisting and survivorship checks) and should be reused as-is with an NSE/BSE calendar file. Extend markdown checks with INR (Rs, rupee symbol), crore/lakh scale consistency, Indian index notation (Nifty 50, Sensex, Bank Nifty), ISIN/exchange format checks, IST timestamps and NSE trading-holiday weekday checks. Add entitlement and as_of/PIT checks against the canonical data record. |
| Data and fields | NSE/BSE trading calendar, Indian index levels for scale hints, ISIN master, entitlement metadata on records. |
| Integration | wrap_with_adapter, difficulty 2 of 5 |
| Output class | data |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |
| user_input | Entered or uploaded by the user | Same | Validation only |

Tests:
- Text 'Reliance revenue Rs 9.6 lakh crore' next to 'Rs 96,000 crore' -> scale-mismatch finding.
- Nifty 50 written as 2,450 when recent level is above 20,000 -> price-scale finding.
- Panel with calendar.csv for NSE omitting Diwali Muhurat session rules -> observation_outside_calendar warning, not crash.
- Text stating 2026-12-11 is Thursday -> weekday mismatch (actual Friday).

### dividend-growth-pullback-screener

Screens for dividend growers (yield, 4-year dividend CAGR, payout and balance-sheet health) that are in an RSI pullback, ranked by a composite score.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep the pipeline (universe -> dividend history -> payout/health -> RSI -> score) and fail-closed health rules. Replace FINVIZ/FMP screener with a native NSE universe; INR market-cap bands; Indian fiscal-year (Apr-Mar) dividend aggregation with interim/final/special labels; adjust per-share dividends for splits and bonus issues. Banks/NBFCs need sector metrics instead of D/E and current ratio. Recalibrate yield, CAGR and score cut-offs on Indian distributions; use a longer RSI warm-up. |
| Data and fields | Adjusted INR EOD, dividend history with ex-date, record date, type (interim/final/special) and FY, split/bonus actions, standalone and consolidated fundamentals, sector taxonomy. |
| Integration | reimplement, difficulty 3 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| fundamentals | Upstox | NSE or BSE corporate data, or a vendor by quote | No first-reported values with publication dates |
| dividends | Upstox corporate actions | BSE corporate actions feed, or NSE corporate data | Regular versus special dividend labelling is unconfirmed |
| quotes | Upstox | NSE delayed or real-time licence | No affordable licensed real-time display |

Tests:
- Company with interim Rs 5 and final Rs 10 in FY2025-26 -> annual Rs 15 on FY basis, not split across calendar years.
- 1:1 bonus issue -> prior per-share dividends halved before CAGR; no false cut.
- Bank stock -> D/E and current-ratio rules skipped, sector module required.

Blockers:
- No verified Indian corporate-action and dividend feed with redistribution rights.

### dividend-growth-ranker

Offline ranker over a dated snapshot (g1-snapshot/v1) that selects up to ten dividend growers with an audited exclusion trail and residual cash weight.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep snapshot contract, input hashing, staged atomic writes, explicit reason codes and vintage honesty. Replace Dow profile with an Indian index profile (constituent count from source), replace symbol regex with instrument_id/ISIN, BIL cash proxy with an explicit INR cash/liquid-fund policy, and exclusion list with sector-taxonomy rules. Normalize regular vs special and FY vs calendar basis. Accept bonus and rights events as well as splits. Recalibrate 5% CAGR, 0.5% yield and 180-day staleness for annual payers. |
| Data and fields | Dated snapshot of Indian index constituents, INR prices, dividend history with FY and type, split/bonus/rights events with verification flag, sector taxonomy. |
| Integration | wrap_with_adapter, difficulty 3 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |
| dividends | Upstox corporate actions | BSE corporate actions feed, or NSE corporate data | Regular versus special dividend labelling is unconfirmed |
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| corporate_actions | Upstox | BSE corporate actions feed, or NSE corporate data | Mergers and demergers not seen in Upstox |
| index_constituents | None, synthetic fixtures | NSE Indices, by quote | Blocked. Historical membership price and depth unknown |

Tests:
- Annual payer whose last ex-date was 300 days ago -> not excluded as stale under India profile.
- Bonus 1:1 event verified -> dividend history adjusted and stock eligible.
- Snapshot with ticker M&M -> accepted via instrument_id, not rejected by regex.
- Fewer than 10 picks -> residual weight assigned to configured INR cash policy, not BIL.

### downtrend-duration-analyzer

Measure historical peak-to-trough downtrend depth and duration across a stock universe and report percentile distributions by sector and cap tier.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep the peak/trough detection algorithm. Replace universe with point-in-time NSE listings including delisted names, cap tiers with AMFI large/mid/small ranks, sectors with an NSE or Finbuzz taxonomy. Add NIFTY 50 / SENSEX index mode. Use adjusted total-return closes. Bundle Plotly locally. |
| Data and fields | Adjusted NSE EOD history incl. delisted securities, AMFI semi-annual cap classification, sector taxonomy. |
| Integration | wrap_with_adapter, difficulty 3 of 5 |
| Output class | calculation |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| fundamentals | Upstox | NSE or BSE corporate data, or a vendor by quote | No first-reported values with publication dates |
| sector_taxonomy | NSE Indices public classification for reference, plus own theme tags | Own taxonomy, or a licensed classification | Right to redistribute the mapping |

Tests:
- NIFTY 50 index series with a known 2020 drawdown fixture -> peak, trough, depth and duration match hand-computed values
- Universe fixture containing a delisted stock -> stock included up to delisting (no survivorship drop)
- Stock ranked 101 by AMFI -> classified mid cap regardless of USD tier

Blockers:
- No survivorship-free NSE history source selected.

### drawdown-circuit-breaker

Reads realized P&L from trader-memory-core thesis files and decides TRADING_ALLOWED, COOLDOWN or HALTED from daily loss, losing streak, weekly and monthly drawdown limits.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep rule set and precedence. Switch accounting day to Asia/Kolkata and XNSE sessions, INR P&L net of all charges, include F&O daily MTM and open-position unrealized losses, reconcile journal against broker contract notes, measure cooldown in trading sessions not wall-clock hours. |
| Data and fields | Journal of trades with INR realized P&L net of charges, broker contract notes or P&L statement, open-position MTM, NSE calendar. |
| Integration | overlay_needed, difficulty 2 of 5 |
| Output class | calculation |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |
| user_input | Entered or uploaded by the user | Same | Validation only |

Tests:
- Loss booked 2026-03-02 00:30 IST -> counted on 2026-03-02 IST, not 2026-03-01 ET.
- Two losses Friday afternoon, cooldown 1 session -> TRADING_ALLOWED from Monday open, not after 24 wall-clock hours on Saturday.
- Empty state dir -> REVIEW_REQUIRED or explicit warning, not silent TRADING_ALLOWED.

### dual-axis-skill-reviewer

Scores a skill on a deterministic structure/scripts/tests/safety axis and merges an optional LLM review JSON into a weighted final score with improvement items below 90.

|  |  |
|---|---|
| Status | market_neutral |
| Method | Keep both axes and the weighting unchanged. Add Finbuzz checks: declared market support (US/IN), India fixtures present, entitlement and permission declarations, no network or credential use in tests. Run target tests only in an isolated sandbox with no secrets, since it executes untrusted skill code. |
| Data and fields | Skill metadata with market and capability status, India fixture inventory. |
| Integration | wrap_with_adapter, difficulty 2 of 5 |
| Output class | data |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- Skill declaring market IN with no India fixtures -> deduction and improvement item.
- Test suite that opens a network socket inside sandbox -> blocked and flagged, score not inflated.
- Same skill and seed run twice -> identical auto score.

### earnings-calendar

Fetches the FMP earnings calendar for a date range, filters to US-listed mid-cap+ companies via profiles and renders a day-by-day markdown report with BMO/AMC timing.

|  |  |
|---|---|
| Status | equivalent_needed |
| Method | Keep the date-range fetch, zero-result reason codes and report layout. Replace source with exchange board-meeting/financial-results intimations (NSE/BSE) or an entitled vendor; filter by instrument master and INR market-cap bands; show IST times and pre-open/during-market/post-market buckets for NSE session hours; track revisions of meeting dates and quarter-end basis (standalone vs consolidated results). Consensus estimates only from an entitled source. |
| Data and fields | Board-meeting dates for results, intimation timestamp, revision history, quarter, instrument_id, INR market cap, optional consensus EPS/revenue. |
| Integration | reimplement, difficulty 3 of 5 |
| Output class | data |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| earnings_calendar | Manual entry from company notices | BSE results calendar feed | No free API with clear rights |
| fundamentals | Upstox | NSE or BSE corporate data, or a vendor by quote | No first-reported values with publication dates |
| estimates | None | Unknown, ask vendors | Blocked |

Tests:
- Board meeting moved from 2026-01-20 to 2026-01-23 -> event shows latest date and revision history.
- Results announced 16:10 IST -> bucketed post-market, not AMC in ET.
- Company below INR cap floor -> excluded with reason code, not silent.

Blockers:
- No confirmed licensed feed for NSE/BSE board-meeting and results calendars.

### earnings-trade-analyzer

Scores stocks that just reported earnings on gap size, 20-day pre-earnings trend, volume trend, and 200/50-day MA position, then grades them A-D with guidance.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep 5-factor weights (25/30/20/15/10, scripts/scorer.py:22-28) and gap logic. Replace calendar with exchange results announcements including board-meeting outcome time; map announcement time to the first tradable session (during-market results gap is intraday, not open-to-close); INR cap floor and recalibrated price floor; XNSE calendar; adjusted bars. Results often land during market hours, so a third timing class is required. |
| Data and fields | Financial results announcements with timestamps, NSE adjusted daily OHLCV 250 sessions, market cap INR, NSE calendar. |
| Integration | overlay_needed, difficulty 3 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| earnings_calendar | Manual entry from company notices | BSE results calendar feed | No free API with clear rights |
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| fundamentals | Upstox | NSE or BSE corporate data, or a vendor by quote | No first-reported values with publication dates |

Tests:
- Results filed 14:10 IST -> reaction session is same day measured from intraday price at filing, flagged timing=during_market; not treated as AMC.
- Results filed 18:30 IST Friday -> gap = Monday open / Friday close.
- Announcement on exchange holiday -> next NSE session used; no zero-gap warning silently scored.

Blockers:
- Licensed India results calendar with precise filing timestamps not selected.

### economic-calendar-fetcher

Fetches FMP economic calendar events for a date range (max 90 days), validates rows and prints JSON or text; filtering and impact narrative are left to the assistant.

|  |  |
|---|---|
| Status | equivalent_needed |
| Method | Keep validation and range guard. Add India events from official sources (RBI MPC schedule and policy releases, MoSPI CPI/IIP/GDP release calendars) via an adapter with explicit timezone (IST), publication time and revision tracking. Distinguish 'no event scheduled' from 'source missing'. FMP coverage of India events to be evaluated, not assumed. |
| Data and fields | RBI and MoSPI release calendars, actual/previous/consensus values with units, release timestamps in IST, revision flags. |
| Integration | wrap_with_adapter, difficulty 3 of 5 |
| Output class | data |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| macro | MoSPI API; RBI downloads by hand | Same sources once terms are confirmed | Release times and revisions |

Tests:
- Fetch for market=IN in a week containing an RBI MPC decision -> event present with IST timestamp and source RBI.
- CPI revised after release -> revision stored, original preserved.
- Source unreachable -> error with source name, not empty list.

Blockers:
- Machine-readable RBI/MoSPI release calendar access not verified.

### fxmacrodata-calendar

Fetches the FXMacroData release calendar for one currency, validates schema and point-in-time data quality, and filters by market tier.

|  |  |
|---|---|
| Status | equivalent_needed |
| Method | Keep strict validation, redaction and PIT warnings. Evaluate whether FXMacroData covers INR releases with adequate tiering and rights; if not, fall back to RBI/MoSPI adapters shared with economic-calendar-fetcher. Must distinguish unsupported currency from no scheduled events. |
| Data and fields | INR release calendar with IST times, tiering, PIT flags; fallback RBI/MoSPI calendars. |
| Integration | wrap_with_adapter, difficulty 2 of 5 |
| Output class | data |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| macro | MoSPI API; RBI downloads by hand | Same sources once terms are confirmed | Release times and revisions |

Tests:
- --currency inr with no INR coverage -> explicit unsupported-currency result, not empty events.
- Keyless request returning non-PIT data -> warning present in warnings[].

Blockers:
- FXMacroData INR coverage, licensing and redistribution rights unknown.

### edge-candidate-agent

Scan a daily OHLCV parquet for rule-based anomalies (breakout, gap, panic reversal, correlation lead-lag, calendar, news, futures) and emit ranked research tickets plus exportable strategy.yaml candidates for an external trade-strategy-pipeline.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep the detector logic and ticket contract shape but add market, exchange, instrument_id (ISIN+segment), currency and schema_version to every artifact. Replace SPY with NIFTY 50 TRI and breadth with a point-in-time NIFTY 500 universe. Fix date handling to Asia/Kolkata session dates. Replace share-count liquidity with INR turnover and impact-cost floors. Treat circuit-locked bars (high==low at band) as censored: exclude from signal and from fills. Recalibrate gap (4%/6%), panic (-7%) and relative-volume thresholds on NSE history; for 5%/10% band stocks a -7% day is impossible. Replace cost model with versioned India cost table; mark panic/short ideas as not executable overnight in cash (no naked shorts, SLB/F&O only). |
| Data and fields | Adjusted NSE EOD OHLCV parquet with ISIN, series (EQ/BE), daily price band, turnover; NIFTY 50/500 TRI and point-in-time constituents; corporate-action adjustments; optional exchange announcements with disclosure timestamps for news reactions. |
| Integration | wrap_with_adapter, difficulty 4 of 5 |
| Output class | commentary |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| news_search | Web search through the user's AI client; Upstox news | A licensed news API or vendor news feed | Rights and archive depth |
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- Parquet with IST-midnight timestamps for 2026-03-02 -> tickets dated 2026-03-02, not 2026-03-01
- Stock on 5% band closing -5% at lower circuit (high==low) -> no panic_reversal ticket and censoring counter incremented
- Universe with RELIANCE on NSE and BSE -> single instrument_id, no duplicate ticket
- Exported strategy.yaml -> universe 'nse_equities', cost_model references India cost table version, not commission_per_share 0

Blockers:
- External trade-strategy-pipeline repo required by validate_candidate.py is not in the checkout.
- Licensed adjusted NSE EOD history with price bands and point-in-time constituents not selected.

### edge-concept-synthesizer

Cluster edge tickets and hints by (hypothesis, mechanism, regime) into templated edge concepts with thesis, invalidation signals and playbooks.

|  |  |
|---|---|
| Status | market_neutral |
| Method | Logic is market-neutral and can stay. Add market/instrument fields so concepts never mix NSE and US tickets, take as_of from the run not max(ticket date), raise min support above 1, and add India keywords (promoter pledge, bulk/block deal, QIP, SEBI order, F&O ban entry, results date). Remove news_reaction from exportable families until an exporter exists. |
| Data and fields | A4 tickets and A5 hints that carry market and instrument_id; India event keyword list. |
| Integration | wrap_with_adapter, difficulty 2 of 5 |
| Output class | commentary |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- One ticket only with --min-ticket-support 1 -> Finbuzz wrapper refuses to call it a concept (support <3 flagged insufficient)
- Tickets from 2026-03-02 and 2026-03-09 -> concept as_of equals run as_of, and mixed dates are flagged
- Ticket family news_reaction -> export_ready_v1 false

### edge-hint-extractor

Turn market_summary, anomalies, news reactions and optional LLM ideas into a capped list of structured edge hints.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep rule hints. Fix the low-volume bug, drop undated news, and use exchange disclosure timestamps (NSE/BSE announcement time) with a 15:30 IST session cutoff so after-close news maps to the next session. Recalibrate news threshold for 5/10/20% band stocks. Replace --llm-ideas-cmd with a governed Finbuzz inference call that logs prompt and model. |
| Data and fields | A2/A3 artifacts from the India detector; corporate announcement feed with timestamps (licensed or exchange-permitted source). |
| Integration | wrap_with_adapter, difficulty 2 of 5 |
| Output class | commentary |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |
| news_search | Web search through the user's AI client; Upstox news | A licensed news API or vendor news feed | Rights and archive depth |

Tests:
- anomaly rel_volume z=-3.0 -> no 'Participation spike' hint (upstream emits one)
- news row with missing timestamp and --as-of 2026-03-02 -> row rejected, not used
- announcement at 16:10 IST on 2026-03-02 -> attributed to session 2026-03-03

Blockers:
- Rights to process exchange corporate announcements in an AI product unconfirmed.

### edge-pipeline-orchestrator

Run the edge chain auto_detect -> hints -> concepts -> drafts -> review/revise loop -> export as subprocesses and write a pipeline run manifest.

|  |  |
|---|---|
| Status | market_neutral |
| Method | Do not wrap the subprocess chain. Reimplement as a typed Finbuzz workflow (durable steps, artifact store, market-tagged A1-A10 contracts) that keeps the stage order and review loop, forwards as_of to every stage, applies the bias checklist, exports the revised draft, and never overwrites without a version bump. |
| Data and fields | Same as the stages; every artifact tagged market=IN, exchange, instrument_id, as_of IST. |
| Integration | reimplement, difficulty 3 of 5 |
| Output class | commentary |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- Draft revised in review loop then exported -> exported strategy equals the revised draft hash, not the design-stage ticket
- Condition 'ret_1d <= -0.07' after revision -> threshold unchanged (upstream rounds to '<= -0')
- --as-of 2026-03-02 -> every stage artifact records as_of 2026-03-02

### edge-signal-aggregator

Merge signals from edge tickets, concepts, hints, themes, sectors and institutional flow into deduplicated, weighted conviction rankings with contradiction flags.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep weighting, dedup and contradiction logic. Key dedup on instrument_id (ISIN+segment) so NSE and BSE listings merge. Replace 13F flow with quarterly shareholding pattern plus FPI/DII aggregate flows, labelled as a lagged proxy. Require every input to carry direction, as_of and source schema; compute recency from run as_of, not wall clock. |
| Data and fields | Market-tagged edge artifacts; theme and sector outputs on NSE sector taxonomy; shareholding pattern and FPI/DII flow data with disclosure dates. |
| Integration | wrap_with_adapter, difficulty 3 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- Same company signal from NSE and BSE tickers -> one merged signal keyed by ISIN
- Replaying the same inputs a week later with the same as_of -> identical scores (upstream changes with wall clock)
- LONG theme signal and edge ticket with direction SHORT on the same instrument -> contradiction flagged

### edge-strategy-designer

Convert edge concepts into strategy draft variants (core, conservative, research_probe) under a risk profile, and emit export tickets for exportable families.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep profiles and variant logic. Add instrument/product type (CNC delivery vs MIS intraday), lot or tick size where relevant, India cost table version, and a stop feasibility check against the instrument price band (a 7% stop on a 5% band stock can gap through several sessions). Carry time_stop_days and invalidation into tickets. Mark short-side drafts as F&O/SLB only. |
| Data and fields | A7 concepts with market tags; instrument master with price band, tick size, F&O eligibility and lot size; India cost table. |
| Integration | wrap_with_adapter, difficulty 2 of 5 |
| Output class | commentary |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- panic_reversal concept with 5-day time stop -> ticket holding_horizon '5D' (upstream always '20D')
- Draft stop_loss_pct 0.07 on a 5% band stock -> feasibility warning recorded
- Short-side draft on a non-F&O stock -> marked not executable

### edge-strategy-reviewer

Score strategy drafts against eight text and structure criteria (C1-C8) to PASS/REVISE/REJECT with revision instructions and an optional self-declared bias checklist.

|  |  |
|---|---|
| Status | market_neutral |
| Method | Keep it as a lint pass only, renamed so it is not mistaken for validation. Replace C3 with an actual signal count from India data, C7 with an INR turnover/impact-cost check, and make the bias checklist mandatory with India items (circuit censoring, T+1, STT/stamp-duty costs, SLB borrow, F&O ban periods, survivorship incl. delisted and suspended stocks). |
| Data and fields | A8 drafts; signal counts from Finbuzz backtester; India bias checklist. |
| Integration | overlay_needed, difficulty 2 of 5 |
| Output class | commentary |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- Draft with conditions containing only 'rel_volume >= 1.5' -> C7 does not pass on the substring 'volume' alone
- Draft over 50 NIFTY stocks with 3 conditions -> C3 uses computed trade count, not 252*0.8^3
- Bias checklist omitted -> Finbuzz wrapper returns REVISE, never PASS

### exposure-coach

Combine regime, top-risk, breadth, uptrend, FTD, theme, sector and institutional-flow artifacts into one equity exposure ceiling and posture.

|  |  |
|---|---|
| Status | equivalent_needed |
| Method | Keep the weighted aggregation and ceiling logic as a policy engine. Feed it only Indian-market artifacts carrying an explicit market field. Replace 13F flow with NSE/NSDL FII/DII flows, US sectors with NIFTY sector indices, America/New_York with Asia/Kolkata. Express limits as INR risk budgets. Gate the output behind the Finbuzz advice policy because it states an exposure percentage. |
| Data and fields | India versions of every upstream artifact; FII/DII daily flows (NSDL/NSE); NIFTY sector indices. |
| Integration | overlay_needed, difficulty 4 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- Zero inputs -> result is 'insufficient inputs', not composite 50 with a 50% ceiling
- US breadth artifact passed with an India regime artifact -> run rejected for market mismatch
- ftd artifact with status 'No FTD' -> treated as missing or neutral, not as score 0
- --require-provenance with a stale top-risk artifact (5 NSE sessions old) -> rejected, not only breadth/uptrend gated

Blockers:
- All eight upstream inputs need India equivalents first.
- Exposure percentage advice may be investment advice under SEBI rules.

### finviz-screener

Maps a natural-language request to FINVIZ filter codes and opens the resulting FINVIZ screener URL in a browser; fetches no data itself.

|  |  |
|---|---|
| Status | equivalent_needed |
| Method | Reimplement as a typed filter DSL compiled to SQL over the native India universe. Keep the NL-to-filter mapping vocabulary and the confirm-filters-before-run step. Replace dollar cap buckets with INR crore buckets (SEBI large/mid/small cap lists), exchanges NSE/BSE, India sector taxonomy. Never send NSE tickers to FINVIZ and never scrape. The upstream FINVIZ path stays unchanged for US symbols under the US market profile; the two paths are separate and never share a filter table. |
| Data and fields | Native screen table: price, traded value, market cap INR, sector/industry, index membership, fundamentals ratios, technical fields. |
| Integration | reimplement, difficulty 3 of 5 |
| Output class | data |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| user_input | Entered or uploaded by the user | Same | Validation only |

Tests:
- 'midcap pharma above 200 DMA' -> DSL {cap_bucket: mid, sector: pharma, close_gt_sma200: true} and a SQL plan, no external URL.
- Unknown filter code -> validation error listing allowed codes, not a warning.
- No browser subprocess is ever spawned in the server tool.

Blockers:
- SEBI cap-category list and India screen dataset not yet sourced.

### ftd-detector

Track O'Neil rally attempts and Follow-Through Days on S&P 500 and Nasdaq, plus post-FTD health and distribution days.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep the rally state machine. Map NIFTY 50 (primary) and NIFTY 500 or NIFTY Bank (secondary) into the offline --input-dir snapshot, relabel indices, swap XNYS early-close logic for an XNSE calendar, and recalibrate gain thresholds to NIFTY volatility. Define index volume explicitly (aggregate constituent turnover or a futures/ETF proxy) because zero volume is treated as a gap. |
| Data and fields | NIFTY 50 / NIFTY 500 EOD OHLC; a defined volume series (NSE index turnover or constituent aggregate); NSE calendar. |
| Integration | wrap_with_adapter, difficulty 3 of 5 |
| Output class | calculation |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| quotes | Upstox | NSE delayed or real-time licence | No affordable licensed real-time display |

Tests:
- NIFTY 50 fixture: 4% decline with 3 down days, then day-5 gain of 1.6% on higher volume -> FTD confirmed on day 5 (with recalibrated threshold)
- Index bars with volume 0 -> run reports a volume data gap, not an FTD
- Muhurat trading session in the window -> handled by XNSE calendar and not counted as a full session for volume comparison

Blockers:
- No agreed definition and source for NIFTY index volume.
- No XNSE venue in vendored _market_calendar.py.

### futures-position-sizer

Sizes a futures position in whole contracts from risk budget and stop distance using a verified contract-spec table, either from explicit inputs or from a contrarian-setup-gate READY_FOR_PLAN report.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep exact Fraction floor sizing, fail-closed config/NO_TRADE split and gate normalization. Replace static table with a dated India contract master (NIFTY, BANKNIFTY, stock futures, MCX) giving lot size as multiplier, tick, expiry, settlement type; risk in INR; enforce whole lots; add SPAN plus exposure margin check against available funds; warn on physical settlement for stock futures near expiry. |
| Data and fields | Dated NSE/MCX contract master (lot size, tick, expiry, settlement), SPAN and exposure margin files, INR account funds. |
| Integration | overlay_needed, difficulty 3 of 5 |
| Output class | calculation |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| user_input | Entered or uploaded by the user | Same | Validation only |
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- NIFTY lot size from master on as-of date, entry/stop 100 points apart, 1% of 10 lakh -> contracts floor(10000/(100*lot)) and NO_TRADE when < 1.
- Lot size changed on revision date -> sizing uses lot effective on as-of date.
- Stock future 2 sessions before expiry -> warning physical_settlement_risk.
- Required margin above available funds -> NO_TRADE insufficient_margin.

Blockers:
- Lot sizes, ticks and margins must come from dated exchange files; not memorized values.

### ibd-distribution-day-monitor

Count IBD distribution days on QQQ/SPY, classify market risk and map it to a TQQQ/QQQ exposure policy.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep detection, configured through config with NIFTY 50 and NIFTY Bank or NIFTY 500 symbols and an XNSE calendar. Drop the TQQQ leveraged-ETF policy (no 3x Indian ETF); replace with an explicit index-ETF or cash posture policy behind the advice gate. Recalibrate thresholds and define index volume. |
| Data and fields | NIFTY index or ETF (e.g. NIFTYBEES) EOD OHLCV with valid volume; NSE calendar. |
| Integration | wrap_with_adapter, difficulty 3 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |

Tests:
- Fixture with 6 NIFTY 50 distribution days in 25 sessions and close below 50MA -> SEVERE (recalibrated) with Indian labels
- --instrument TQQQ under India profile -> rejected as not applicable
- --as-of 200 sessions back -> enough history fetched or run fails closed (upstream fetches only recent lookback+5)

Blockers:
- No Indian 3x leveraged ETF; posture policy must be redefined and approved.
- Index volume definition and XNSE calendar missing.

### institutional-flow-tracker

Screens and analyzes quarter-over-quarter changes in 13F institutional ownership from FMP aggregate summaries and grades reliability by holder breadth.

|  |  |
|---|---|
| Status | equivalent_needed |
| Method | Reimplement. 13F has no India equivalent. Use quarterly shareholding pattern (promoter, promoter pledge, FPI, MF, insurance, other DII, retail) as distinct indicators with their disclosure dates, daily bulk and block deals, and optionally MF monthly portfolio disclosures. Keep quarter-over-quarter delta logic and reliability grading concept, but grade on disclosure completeness, not 13F filer counts. Never label these as '13F'. |
| Data and fields | Quarterly shareholding pattern by category with filing date, bulk/block deal files, MF scheme portfolios, market cap INR, industry classification. |
| Integration | reimplement, difficulty 4 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| ownership | Upstox shareholding | BSE shareholding feed, or NSE corporate data | Quarterly only, so not a 13F equivalent. Filing dates needed |
| fundamentals | Upstox | NSE or BSE corporate data, or a vendor by quote | No first-reported values with publication dates |
| sector_taxonomy | NSE Indices public classification for reference, plus own theme tags | Own taxonomy, or a licensed classification | Right to redistribute the mapping |

Tests:
- FPI holding 18.2% -> 21.0% quarter over quarter -> reported as FPI +2.8 pp with both filing dates; not converted to a holder count.
- Shareholding for latest quarter not yet filed -> previous quarter used and staleness shown; no fabricated zero change.
- Bulk deal by a fund on 2026-03-05 shown as separate event with source, not merged into quarterly delta.

Blockers:
- Entitled source for shareholding patterns, bulk/block deals and MF portfolios not selected.

### kanchi-dividend-review-monitor

Applies T1-T6 anomaly rules (dividend cut, coverage, leverage, filing red flags, multi-factor) to held dividend stocks and builds a manual review queue.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep T1-T6 structure, manual queue and no auto-selling. Replace T4 keywords with Indian disclosure triggers from NSE/BSE announcements (auditor resignation, qualified opinion, SEBI order, default on debt, pledge increase) reviewed by a specialist. Compare dividends on FY annual totals so interim vs final does not trigger T1. Map REIT/InvIT distribution coverage. Recalibrate ICR 2.5 and capital-return 1.10 FCF thresholds. |
| Data and fields | Holdings snapshot, FY dividend history by type, standalone/consolidated FCF, net debt, interest cover, exchange announcement text and categories, promoter pledge data. |
| Integration | wrap_with_adapter, difficulty 3 of 5 |
| Output class | commentary |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |
| dividends | Upstox corporate actions | BSE corporate actions feed, or NSE corporate data | Regular versus special dividend labelling is unconfirmed |
| fundamentals | Upstox | NSE or BSE corporate data, or a vendor by quote | No first-reported values with publication dates |
| filings | Exchange announcement pages, read by hand | BSE or NSE announcement feeds | No licensed low-cost feed; scraping is not allowed |

Tests:
- Interim Rs 4 followed by final Rs 8 then next interim Rs 4 -> no T1 cut.
- Announcement 'resignation of statutory auditor' -> T4 finding.
- Missing filings text -> explicit data_missing finding, not silent OK.

Blockers:
- No licensed machine-readable feed of NSE/BSE corporate announcements confirmed.

### kanchi-dividend-sop

Deterministic Kanchi 5-step dividend procedure: regular-dividend basis and yield floor, sector-aware payout safety, structural-event cap, verdict tier and yield-alpha pullback entry targets.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep the verdict tier, fail-safe defaults, regular-vs-special classification, 60-month regular-only yield reconstruction, original-currency evidence gate and evidence_ref provenance. Make INR a native valuation basis (no currency review for INR issuers). Replace SEC with NSE/BSE announcements and company IR in the event hierarchy. Replace US bank module with Indian bank/NBFC metrics (CRAR/CET1 per RBI rules, GNPA/NNPA, PCR) and REIT module with Indian REIT/InvIT distribution rules, both needing specialist review. Treat interim/final as semiannual or annual FY cadence. Recalibrate yield floors and alpha for Indian yield levels. Event scan must be a reviewed data step, not unattended WebSearch. |
| Data and fields | INR quotes and adjusted EOD (5y+), dividend history with type and FY, bonus/split actions, GAAP/adjusted EPS (Ind AS, standalone vs consolidated), FCF, bank asset-quality and capital metrics, exchange announcements for M&A/demerger. |
| Integration | wrap_with_adapter, difficulty 4 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| quotes | Upstox | NSE delayed or real-time licence | No affordable licensed real-time display |
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| dividends | Upstox corporate actions | BSE corporate actions feed, or NSE corporate data | Regular versus special dividend labelling is unconfirmed |
| fundamentals | Upstox | NSE or BSE corporate data, or a vendor by quote | No first-reported values with publication dates |
| corporate_actions | Upstox | BSE corporate actions feed, or NSE corporate data | Mergers and demergers not seen in Upstox |
| sector_taxonomy | NSE Indices public classification for reference, plus own theme tags | Own taxonomy, or a licensed classification | Right to redistribute the mapping |
| news_search | Web search through the user's AI client; Upstox news | A licensed news API or vendor news feed | Rights and archive depth |
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- INR issuer with interim/final pattern and no cut -> no CURRENCY-REVIEW, cadence semiannual, Step 1 evaluated on INR.
- Private bank missing GNPA trend -> payout safety HOLD-REVIEW with blocker, never CLEAN-PASS.
- Demerger announced on NSE within window with Step 5 TRIGGERED -> verdict capped HOLD-REVIEW and T1 blocked.
- Fewer than 54 valid of 60 month-end observations -> yield target withheld, signal ASSUMPTION-REQUIRED.

Blockers:
- Indian bank/NBFC and REIT/InvIT safety thresholds are regulatory-domain facts not yet sourced.
- Event scan relies on Claude WebSearch curation; unattended runs are non-deterministic.

### kanchi-dividend-us-tax-accounting

Builds a US dividend tax planning sheet: qualified vs ordinary likely classification by holding-period window and instrument type, plus an account-location hint.

|  |  |
|---|---|
| Status | not_applicable |
| Method | Retain this US path unchanged for US-resident or US-holding users. Do not adapt it to India. Build a separate, versioned India tax rules engine (residency, account type, dividend taxation and TDS, capital gains holding periods, treaty relief for foreign holdings) whose rules and rates are authored and signed off by a tax specialist; no rates hard-coded from this skill. |
| Data and fields | For the separate India engine: residency status, PAN/TDS records, dividend receipts, acquisition dates and costs, account type; all specialist-defined. |
| Integration | wrap_as_is, difficulty 1 of 5 |
| Output class | commentary |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| user_input | Entered or uploaded by the user | Same | Validation only |
| dividends | Upstox corporate actions | BSE corporate actions feed, or NSE corporate data | Regular versus special dividend labelling is unconfirmed |
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- Market=IN user invokes skill -> routed to India tax engine or a 'not available' notice, never US 61/91-day output.
- US holding of a resident Indian -> US sheet produced plus notice that Indian tax treatment needs the India engine.

Blockers:
- India tax rules engine does not exist and requires a qualified tax specialist.

### macro-regime-detector

Classify the cross-asset macro regime from monthly ETF ratios and the Treasury yield curve.

|  |  |
|---|---|
| Status | equivalent_needed |
| Method | Keep the ratio-and-score structure. Add the RBI repo rate and MPC stance. Replace: RSP/SPY with NIFTY 50 Equal Weight/NIFTY 50; IWM/SPY with NIFTY Smallcap 250/NIFTY 50; TLT/SHY and the curve with G-Sec 10Y vs 2Y (or 91-day T-bill); HYG/LQD with AAA vs AA/A corporate spreads (proxy, no liquid HY ETF); XLY/XLP with NIFTY Auto or Consumer Durables vs NIFTY FMCG; equity vs bonds with NIFTY vs a G-Sec or Bharat Bond index. Add USDINR and FII flows. Record release date, period and revision in IST. Recalibrate all bands. |
| Data and fields | NSE index EOD series; RBI DBIE / CCIL G-Sec yields; corporate bond spread series (vendor); USDINR (RBI reference rate); FII flows. |
| Integration | reimplement, difficulty 4 of 5 |
| Output class | commentary |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| macro | MoSPI API; RBI downloads by hand | Same sources once terms are confirmed | Release times and revisions |

Tests:
- Fixture with 10Y G-Sec 7.0% and 2Y 7.2% -> curve inverted (-0.2) and posture names use G-Sec, not TIPS/Treasuries
- Credit spread component missing -> weight redistributed and component marked unavailable (upstream scores 0)
- Run mid-month -> current incomplete month excluded from month-end ratios

Blockers:
- No licensed Indian credit-spread series and no equal-weight/HY equivalents verified.
- yfinance is not an acceptable production dependency (spec 10.1).

### manifoldbt-backtester

Run a single-symbol, long-only rules backtest through the third-party manifoldbt engine from a small JSON spec and bridge the result into backtest-expert inputs.

|  |  |
|---|---|
| Status | adaptable |
| Method | Use only after licence review. Feed NSE bars via an adapter; add whole-share or lot sizing, side-dependent India costs (STT on sell for delivery, stamp duty on buy, exchange and SEBI fees, GST, DP charge) by post-processing fills against the versioned cost table, and reject or delay fills on circuit-locked bars. Keep long-only for cash equities. |
| Data and fields | NSE OHLCV per symbol in engine format; price band history; lot and tick size; India cost table. |
| Integration | wrap_with_adapter, difficulty 3 of 5 |
| Output class | calculation |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| intraday | Upstox; Dhan for 5 years | NSE delayed snapshot, or TrueData / Global Datafeeds with exchange approval | Real-time starts around Rs 25,50,000 a year |

Tests:
- Buy-and-hold 1 year in a NSE stock with 100000 INR -> whole shares only and net P&L lower than gross by the cost table amounts
- Entry signal on an upper-circuit-locked bar -> no fill that day
- 4.99-year test -> years_tested passed to backtest-expert is 4.99 or rounded explicitly, not truncated to 4

Blockers:
- pip package manifoldbt is unpinned and the engine is under a 'Manifold-BT Engine License' that may forbid commercial resale or hosting.

### market-breadth-analyzer

Score S&P 500 breadth health (0-100) from TraderMonty's breadth CSV across six components with exposure zones.

|  |  |
|---|---|
| Status | adaptable |
| Method | Best adapter case and candidate first slice. Generate an India CSV in the same schema from point-in-time NIFTY 500 constituents and pass it via --detail-url (price column holds NIFTY 500 despite its S&P500_Price name). Rebuild peak, trough and bearish-signal flags with a documented algorithm, and recalibrate thresholds on NIFTY 500 history. |
| Data and fields | Finbuzz-computed NIFTY 500 breadth CSV (adjusted NSE bars, point-in-time membership), hosted on an http URL the script can GET. |
| Integration | wrap_with_adapter, difficulty 3 of 5 |
| Output class | calculation |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| breadth_csv | Computed by Finbuzz from end-of-day prices and an index universe | Same, from licensed data | Inherits the price and constituent gaps |

Tests:
- India CSV fixture via --detail-url -> report metadata names the India source, not 'TraderMonty'
- India CSV whose last row is 6 NSE sessions old -> freshness evaluated on that CSV (upstream checks the default URL)
- Breadth_200MA_Trend 0 with no signal -> treated as neutral/missing, not 'fully bearish' 10

Blockers:
- Upstream CSV generator (peak/trough/bearish flags) is outside this repo, so its algorithm is unknown.
- TraderMonty CSV use rights unconfirmed.

### market-environment-analysis

LLM-driven global market environment report (indices, FX, commodities, yields, VIX, risk-on/off) with a small calendar-aware utility script.

|  |  |
|---|---|
| Status | equivalent_needed |
| Method | Keep the report structure. Replace the data list with NIFTY 50, SENSEX, NIFTY Bank, India VIX, USDINR, 10Y G-Sec, Brent and gold in INR, FII/DII flows, RBI and MoSPI releases; add XNSE to the session utility and count event days on XNSE. Require cited, timestamped (IST) sources for every number. Rebuild VIX bands for India VIX. |
| Data and fields | Licensed NSE/BSE index quotes, India VIX, RBI reference rates, RBI/MoSPI release calendar, news search with citations. |
| Integration | overlay_needed, difficulty 3 of 5 |
| Output class | commentary |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| news_search | Web search through the user's AI client; Upstox news | A licensed news API or vendor news feed | Rights and archive depth |
| quotes | Upstox | NSE delayed or real-time licence | No affordable licensed real-time display |
| macro | MoSPI API; RBI downloads by hand | Same sources once terms are confirmed | Release times and revisions |
| chart_image | Image supplied by the user, or a chart drawn from our own data | Same | Vision model accuracy on Indian charts is untested |

Tests:
- --as-of 2026-11-02T10:00:00+05:30 on an NSE trading day -> XNSE reported open (needs adapter)
- Event date 5 NSE sessions ahead spanning an NSE-only holiday -> count excludes the holiday
- Report without a source timestamp for India VIX -> fails the citation check

Blockers:
- Vendored _market_calendar.py has no XNSE/XBOM venue.
- Real-time quote display rights for NSE data unconfirmed (SEBI and exchange redistribution rules).

### market-news-analyst

LLM workflow that collects the past 10 days of market-moving news via web search and ranks events by a heuristic impact score.

|  |  |
|---|---|
| Status | equivalent_needed |
| Method | Keep the 6-step workflow and impact scoring idea. Replace searches with RBI MPC, CPI/IIP/GDP (MoSPI), Union Budget, SEBI circulars, NSE/BSE corporate filings, top NIFTY constituents' results, FII flows and monsoon. Replace sources with RBI, SEBI, NSE/BSE announcements, PIB and reputable Indian wires. Recalibrate bands on NIFTY 50, 10Y G-Sec and USDINR. Require IST timestamps and citations per event. |
| Data and fields | News search with publication timestamps; NSE/BSE corporate announcements; RBI/MoSPI/SEBI releases; NIFTY daily moves. |
| Integration | overlay_needed, difficulty 2 of 5 |
| Output class | commentary |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| news_search | Web search through the user's AI client; Upstox news | A licensed news API or vendor news feed | Rights and archive depth |
| quotes | Upstox | NSE delayed or real-time licence | No affordable licensed real-time display |

Tests:
- Fixture: RBI MPC 25bp cut with NIFTY +1.3% and NIFTY Bank +2.5% -> Major price impact with cross-asset breadth, cited RBI source
- Event dated 12 days before as-of -> excluded from the 10-day window
- Event without a source URL -> dropped, never fabricated

Blockers:
- Commercial news search and content licensing for India news unresolved.

### market-top-detector

Score 2-8 week market-top risk (0-100) from distribution days, leading ETFs, defensive rotation, breadth divergence, index technicals and sentiment.

|  |  |
|---|---|
| Status | equivalent_needed |
| Method | Keep the six-component framework and weight redistribution. Replace: indices with NIFTY 50 and NIFTY 500 or NIFTY Bank; leading basket with NIFTY sector/thematic indices (IT, Auto, Realty, PSU Bank, Smallcap 250); defensive set with NIFTY FMCG, Pharma, IT vs Bank, Auto, Metal; breadth with Finbuzz NIFTY 500 breadth; VIX with India VIX. CBOE equity P/C and VIX3M term structure have no exact equivalent: use NSE index-option PCR and India VIX futures only as calibrated proxies. Margin debt -> NSE MTF data if available. Re-estimate all thresholds; do not reuse US scores or historical-top templates. |
| Data and fields | NIFTY index and sector index EOD; India VIX; NSE option chain PCR; Finbuzz NIFTY 500 breadth; NSE MTF/margin data (availability unverified). |
| Integration | reimplement, difficulty 5 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| quotes | Upstox | NSE delayed or real-time licence | No affordable licensed real-time display |
| options | Upstox option chain | NSE derivatives end-of-day, or a vendor with exchange approval | Historical chains |
| breadth_csv | Computed by Finbuzz from end-of-day prices and an index universe | Same, from licensed data | Inherits the price and constituent gaps |
| macro | MoSPI API; RBI downloads by hand | Same sources once terms are confirmed | Release times and revisions |
| user_input | Entered or uploaded by the user | Same | Validation only |

Tests:
- NIFTY 50 fixture with 5 distribution days in 25 sessions -> distribution component 90 and labels NIFTY 50
- No P/C input but India VIX 11 -> sentiment marked partial, not scored as if P/C were healthy
- Quote with yearHigh 0 -> breadth divergence unavailable, not 'near highs'
- --as-of earlier than today -> refused (keep upstream fail-closed behaviour)

Blockers:
- No validated India equivalents for CBOE equity P/C, VIX3M term structure and margin debt.
- Historical-top templates (2000/2007/2018/2022) are US-only.

### mt5-robot-tester

Batch-run MetaTrader 5 Strategy Tester over Expert Advisor candidates on Windows, parse reports and optimisations, gate finalists, keep cross-run learnings and serve a local dashboard.

|  |  |
|---|---|
| Status | not_applicable |
| Method | Keep as an isolated, global-only Windows worker with no broker login. Do not offer for Indian residents' FX/CFD trading. If NSE data is ever loaded into MT5 custom symbols, run only offline backtests with forward/OOS split enabled and India costs, never live. |
| Data and fields | None for core product; optional custom-symbol NSE bars if licensed for this use. |
| Integration | wrap_as_is, difficulty 4 of 5 |
| Output class | calculation |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| intraday | Upstox; Dhan for 5 years | NSE delayed snapshot, or TrueData / Global Datafeeds with exchange approval | Real-time starts around Rs 25,50,000 a year |
| user_input | Entered or uploaded by the user | Same | Validation only |

Tests:
- Config pointing to a terminal logged into a live account -> worker refuses to start
- Optimisation with ForwardMode=0 -> Finbuzz labels results in-sample only and blocks promotion

Blockers:
- Retail FX/CFD trading by Indian residents on offshore platforms is restricted under RBI/FEMA rules.
- No evidence of a licensed NSE feed inside MT5.

### news-reaction-failure-analyzer

Test whether a crowded futures market failed to react to news favourable to the crowd, using a clustered drift-significance verdict (Shapiro step 2).

|  |  |
|---|---|
| Status | proxy_only |
| Method | Keep reaction_math (pure, adaptable). Parameterise timezone and close time (Asia/Kolkata, 15:30 IST, special sessions). For Indian use the crowding input is the NSE participant-OI proxy (proxy_only, see cot-contrarian-detector); price series from NIFTY/Bank NIFTY futures or indices; events from RBI, MoSPI, SEBI and NSE filings with IST timestamps. Re-verify null false-positive rates on Indian returns. |
| Data and fields | NSE index futures or index EOD series; India event timestamps from official releases; NSE participant OI proxy output. |
| Integration | wrap_with_adapter, difficulty 3 of 5 |
| Output class | calculation |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| news_search | Web search through the user's AI client; Upstox news | A licensed news API or vendor news feed | Rights and archive depth |
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- Event at 15:45 IST -> effective date is the next NSE session
- Event at 14:00 on a shortened session closing 13:00 -> next session (upstream ignores early closes)
- 3 bullish events with adjusted z3 of -1.2 each in separate clusters for a crowded-long proxy -> drift_stat -2.08, CONFIRMED
- Default 10-day window on a Wednesday as-of -> reports at most 2 usable clusters and INSUFFICIENT_EVIDENCE with reason

Blockers:
- Depends on an India crowding proxy that does not exist yet.

### options-strategy-advisor

Prices European options and Greeks with Black-Scholes, estimates historical volatility, and guides an LLM through strategy P/L simulation and earnings plays using user-supplied IV and rates.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep Black-Scholes engine and Greeks. Use a licensed NSE option chain for IV and executable bid/ask, India risk-free (T-bill curve) and discrete dividends, contract lot size from master instead of 100, expiry calendar from exchange, physical settlement for ITM stock options, STT on exercise and other charges. Distinguish theoretical value from executable price. Strategy suggestions are opinion and need policy gating. |
| Data and fields | NSE option chain with bid/ask, OI, IV; dated lot sizes and expiries; T-bill yields; dividend schedule; underlying adjusted closes; charge schedule. |
| Integration | wrap_with_adapter, difficulty 3 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| quotes | Upstox | NSE delayed or real-time licence | No affordable licensed real-time display |
| dividends | Upstox corporate actions | BSE corporate actions feed, or NSE corporate data | Regular versus special dividend labelling is unconfirmed |
| options | Upstox option chain | NSE derivatives end-of-day, or a vendor with exchange approval | Historical chains |
| earnings_calendar | Manual entry from company notices | BSE results calendar feed | No free API with clear rights |
| user_input | Entered or uploaded by the user | Same | Validation only |

Tests:
- NIFTY call, lot size from master on as-of date -> P/L per lot uses that lot, not 100.
- ITM stock option held to expiry -> report flags physical delivery obligation and STT on exercise.
- Missing dividend data -> fails closed or requires explicit q; no silent 0.
- Expiry date taken from exchange calendar, shifted when expiry day is a holiday.

Blockers:
- Licensed India option-chain data and current expiry/lot rules need verification (weekly expiry rules changed recently).
- Strategy recommendations may be regulated advice.

### pair-trade-screener

Screens same-sector stock pairs for correlation and Engle-Granger style cointegration, estimates half-life and z-score, and prints long/short spread signals with share sizing.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep correlation, hedge ratio, half-life and z-score logic but fix statistics (Engle-Granger critical values, multiple-testing control, rolling or out-of-sample beta). Universe from India industry classification with point-in-time membership and adjusted closes aligned on NSE sessions. Short leg must be feasible: F&O stocks via futures (lot sizes) or SLB borrow, since cash shorts must close intraday. Add two-leg charges and margin. |
| Data and fields | Adjusted NSE closes 2 years, industry classification, F&O eligibility and lot sizes, SLB availability, margin and charges. |
| Integration | overlay_needed, difficulty 4 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| fundamentals | Upstox | NSE or BSE corporate data, or a vendor by quote | No first-reported values with publication dates |
| sector_taxonomy | NSE Indices public classification for reference, plus own theme tags | Own taxonomy, or a licensed classification | Right to redistribute the mapping |

Tests:
- Pair where short leg is not in F&O and has no SLB -> excluded with reason short_leg_infeasible.
- Two independent random walks over 500 sessions -> not reported as cointegrated at 5% when proper critical values used.
- Sizing for HDFCBANK/ICICIBANK futures returns whole lots per leg, not fractional shares.

Blockers:
- SLB availability and borrow cost data source not identified.

### parabolic-short-trade-planner

Three-phase short planner: daily screen for parabolic extensions, pre-market plans with SSR and borrow checks and size recipes, and an intraday monitor that evaluates opening-range-low, first-red and VWAP-fail triggers on 5-minute bars.

|  |  |
|---|---|
| Status | equivalent_needed |
| Method | Keep screen math (ROC, MA20 and ATR extension, range expansion) and intraday evaluators. Replace short mechanics entirely: cash-market shorts are intraday-only and must square off; overnight shorts only via stock futures (F&O list) or SLB. Replace SSR with price-band and circuit logic (no Rule 201), apply F&O ban-period list, ASM/GSM exclusions, XNSE session and IST clock, INR liquidity floors. Authorized modes only, paper default, alerts not orders. |
| Data and fields | Adjusted NSE daily and completed 5-minute bars, F&O list and lot sizes, F&O ban list, SLB availability, price bands, surveillance lists, results calendar, broker margin. |
| Integration | reimplement, difficulty 5 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| intraday | Upstox; Dhan for 5 years | NSE delayed snapshot, or TrueData / Global Datafeeds with exchange approval | Real-time starts around Rs 25,50,000 a year |
| quotes | Upstox | NSE delayed or real-time licence | No affordable licensed real-time display |
| fundamentals | Upstox | NSE or BSE corporate data, or a vendor by quote | No first-reported values with publication dates |
| earnings_calendar | Manual entry from company notices | BSE results calendar feed | No free API with clear rights |
| index_constituents | None, synthetic fixtures | NSE Indices, by quote | Blocked. Historical membership price and depth unknown |
| user_input | Entered or uploaded by the user | Same | Validation only |
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- Non-F&O stock with no SLB -> plan blocked short_not_permitted_overnight; intraday plan requires square-off before close.
- Stock in F&O ban period -> no new futures short plan.
- Stock locked at lower circuit -> trigger not executable, no short entry.
- No SSR rule applied in India mode; 10% drop does not create Rule 201 state.

Blockers:
- India short-selling rules (intraday square-off, SLB, F&O ban) and SLB data access need legal and data verification.
- Intraday data and broker inventory integration require approved broker adapter.

### pead-screener

Screens recent earnings gap-ups for post-earnings drift by tracking weekly red-candle pullbacks and breakouts, scoring liquidity and risk/reward, and staging BREAKOUT, SIGNAL_READY, MONITORING or EXPIRED.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep weekly red-candle and breakout logic and R:R scoring. Use India results announcements with timestamps and first eligible session, adjusted NSE bars, INR traded-value floors calibrated on NSE, week completeness from NSE calendar, explicit as-of in IST. Breakout entry as alert for next session only. |
| Data and fields | Results announcements with timestamps, adjusted NSE daily OHLCV, market cap INR, NSE calendar, optional earnings-trade-analyzer India output. |
| Integration | overlay_needed, difficulty 3 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| earnings_calendar | Manual entry from company notices | BSE results calendar feed | No free API with clear rights |
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| fundamentals | Upstox | NSE or BSE corporate data, or a vendor by quote | No first-reported values with publication dates |
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- Week ending Thursday because Friday is an NSE holiday -> treated as complete week.
- Results gap +6% on a during-market announcement -> gap measured per India timing rule and candidate enters MONITORING.
- Stock with 25 crore INR ADV20 -> liquidity score from India calibration, not the $25M rule.

Blockers:
- Licensed results calendar with timestamps needed (shared with earnings-trade-analyzer).

### portfolio-manager

Normalizes holdings from Alpaca or CSV, reconciles broker vs memory positions and supports an LLM-written allocation, risk and rebalance review.

|  |  |
|---|---|
| Status | equivalent_needed |
| Method | Keep normalization, reconciliation contract and concentration thresholds as configurable policy. Replace Alpaca with approved broker adapters (Kite Connect, Upstox candidates) plus CSV import keyed by ISIN and exchange; INR; Nifty 50 / Nifty 500 benchmark; Indian G-sec risk-free series; Indian sector taxonomy. Model T+1 settlement, pledged and unsettled holdings, demat vs broker positions. Remove US tax guidance; route tax to the separate India rules engine. Recalibrate target allocations for Indian asset classes. |
| Data and fields | Broker holdings and positions (qty, avg cost, pledged, T1), ISIN map, INR quotes, Indian sector classification, benchmark index EOD, G-sec yield series. |
| Integration | overlay_needed, difficulty 4 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| user_input | Entered or uploaded by the user | Same | Validation only |
| quotes | Upstox | NSE delayed or real-time licence | No affordable licensed real-time display |
| sector_taxonomy | NSE Indices public classification for reference, plus own theme tags | Own taxonomy, or a licensed classification | Right to redistribute the mapping |
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- CSV row M&M, ISIN INE101A01026, NSE, 10 shares, INR -> accepted and keyed by ISIN (verify ISIN against master).
- Broker shows 100 shares incl. 20 T1 unsettled, memory shows 80 -> reconciliation flags settlement difference, not mismatch error.
- Single stock 18% of INR portfolio -> concentration warning at configured 15% limit.

Blockers:
- Broker API terms for multi-user platforms and data display are unclear.
- HOLD/ADD/TRIM/SELL output is a security-specific opinion.

### position-sizer

Computes long-only share quantity from fixed-fractional, ATR or Kelly risk methods with position and sector caps using Decimal arithmetic.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep Decimal floor sizing and cap logic. Add INR currency, tick rounding from instrument master, lot multiple for F&O, liquidity cap (share of median traded value), charges in the risk budget, and cash/margin availability. Fail closed on risk_pct above policy maximum. |
| Data and fields | INR account size, instrument tick and lot, median traded value, charge schedule, available cash or margin. |
| Integration | wrap_with_adapter, difficulty 2 of 5 |
| Output class | calculation |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| user_input | Entered or uploaded by the user | Same | Validation only |

Tests:
- Account 5,00,000 INR, entry 1000, stop 950, risk 1% -> 100 shares before costs; with charges included risk stays <= 5,000 INR.
- ATR stop rounded to 0.05 tick, not 0.01.
- Kelly inputs W=0.55, R=1 without caps -> position value never exceeds account size.

### pre-trade-discipline-gate

Advisory checklist gate before a manual order that combines candidate answers, market-regime and circuit-breaker artifacts, recent-loss revenge window and an approved-rules ledger into GO, REVIEW_REQUIRED, NO_GO or NO_ACTIONABLE_ORDERS.

|  |  |
|---|---|
| Status | market_neutral |
| Method | Keep decision ranking and checklist semantics. Switch clock to Asia/Kolkata, risk fields to INR, map regime and breaker inputs to India artifacts, store journal per tenant. Output stays advisory: it grants no order permission and never calls a broker. |
| Data and fields | Checklist answers, India regime decision artifact, India circuit-breaker decision, tenant journal and approved rules. |
| Integration | wrap_with_adapter, difficulty 2 of 5 |
| Output class | commentary |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| user_input | Entered or uploaded by the user | Same | Validation only |
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- actual_risk 6,000 INR > planned 5,000 INR -> NO_GO.
- Circuit breaker COOLDOWN artifact -> NO_GO for every actionable candidate.
- Missing market-regime artifact -> REVIEW_REQUIRED.
- Loss at 23:30 IST yesterday within 24h window -> revenge NO_GO.

### residual-edge-analyzer

Regress strategy returns on declared baselines and factors with OLS and Newey-West errors, rolling stability and cost checks, and classify the residual edge without authorising trades.

|  |  |
|---|---|
| Status | adaptable |
| Method | Wrap as is with India baselines: NIFTY 50 TRI or NIFTY 500 TRI, sector indices, size/value/momentum factors built on NSE, and returns net of the India cost table. Convert both sides to excess returns over a T-bill or overnight rate series before regression. Keep HAC, rolling windows and the NOT_AUTHORIZED output. |
| Data and fields | Strategy daily returns (net), NIFTY TRI series, NSE sector indices, Finbuzz-built India factor returns, 91-day T-bill or overnight rate series. |
| Integration | wrap_with_adapter, difficulty 2 of 5 |
| Output class | calculation |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |

Tests:
- Synthetic strategy = 1.0 x NIFTY TRI + noise, rf 6.5% -> BASELINE_EXPLAINED and alpha near zero only after excess-return conversion
- Returns with 30 daily observations -> INSUFFICIENT_EVIDENCE
- Same input twice -> identical output and an input hash recorded by the Finbuzz wrapper

Blockers:
- No licensed India factor library or TRI series selected.

### scenario-analyzer

LLM orchestration that turns a news headline into 18-month base/bull/bear scenarios, first-to-third-order sector impacts and 3-5 US stock picks each way, with a mandatory second-opinion agent.

|  |  |
|---|---|
| Status | equivalent_needed |
| Method | Keep the three-scenario structure and reviewer pass. Replace references with India event patterns (RBI MPC, Union Budget, GST council, monsoon, SEBI orders, crude and INR) and an NSE sector sensitivity matrix; restrict web sources to licensed or permitted news. Because it names stocks to buy or avoid, gate output behind the research-analyst policy class or reduce it to sector-level commentary. |
| Data and fields | Licensed India news search; NSE sector taxonomy; RBI and MoSPI macro releases; India sector sensitivity matrix authored by Finbuzz. |
| Integration | overlay_needed, difficulty 3 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| news_search | Web search through the user's AI client; Upstox news | A licensed news API or vendor news feed | Rights and archive depth |
| user_input | Entered or uploaded by the user | Same | Validation only |

Tests:
- Headline 'RBI cuts repo rate 25 bp' -> scenarios reference India banks/NBFCs/real estate, probabilities sum to 100
- Any output containing named buy/avoid stocks without a policy approval -> blocked by the security_opinion gate
- No search results available -> report states evidence gap instead of inventing news

Blockers:
- Named stock recommendations may be research-analyst activity under SEBI rules.
- Rights to process licensed news text with an LLM unconfirmed.

### sector-analyst

Rank US sectors by uptrend ratio, score cyclical vs defensive regime, flag overbought/oversold and estimate cycle phase, with an LLM scenario report.

|  |  |
|---|---|
| Status | equivalent_needed |
| Method | Keep ranking, regime and phase logic. Replace inputs with Finbuzz-computed uptrend ratios per NIFTY sector index (or NSE industry taxonomy) and regroup Indian sectors (e.g. IT as export-cyclical, FMCG/Pharma defensive, Metal/Energy commodity). Recalibrate 0.37/0.097 and the phase map. Validate any chart image against numeric data. |
| Data and fields | Per-sector uptrend ratios computed from NSE constituents (point-in-time sector membership); NIFTY sector index series. |
| Integration | wrap_with_adapter, difficulty 3 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| breadth_csv | Computed by Finbuzz from end-of-day prices and an index universe | Same, from licensed data | Inherits the price and constituent gaps |
| sector_taxonomy | NSE Indices public classification for reference, plus own theme tags | Own taxonomy, or a licensed classification | Right to redistribute the mapping |
| chart_image | Image supplied by the user, or a chart drawn from our own data | Same | Vision model accuracy on Indian charts is untested |

Tests:
- 11-sector India fixture -> median sector counted in only one half (upstream overlaps)
- Timeseries CSV unreachable -> run marked freshness-unknown in output, not silently fresh
- Sector row with Ratio 'nan' -> rejected as invalid

Blockers:
- Uptrend rule is documented only as Finviz screener criteria (uptrend-analyzer/references/uptrend_methodology.md:10-25); the generator code is not in this repo and USD filters (price > USD 10, mcap > USD 50M) need INR equivalents.
- No India sector taxonomy chosen.

### signal-postmortem

Records outcomes of past signals at fixed holding periods and aggregates accuracy into skill weight feedback and an improvement backlog.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep outcome taxonomy (neutral <0.5%, severe >2%) and aggregation. Replace FMP with entitled NSE/BSE adjusted EOD, count sessions on the NSE calendar, compute realized and hypothetical returns net of charges, record regime at exit. Recalibrate thresholds for Indian volatility and circuit-limit days. |
| Data and fields | Signal records with instrument_id and signal date, adjusted INR EOD bars, exchange holiday calendar, cost model. |
| Integration | wrap_with_adapter, difficulty 3 of 5 |
| Output class | calculation |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| user_input | Entered or uploaded by the user | Same | Validation only |

Tests:
- Signal on Thursday before Diwali holiday -> 5-session horizon skips exchange holidays.
- Split between signal and exit -> return computed on adjusted basis, not a false -50%.
- Batch signal_id ../x -> rejected, no file outside reports/postmortems.

### skill-designer

Builds a Claude CLI prompt from a JSON skill idea plus repository references, instructing Claude to scaffold a complete new skill directory.

|  |  |
|---|---|
| Status | market_neutral |
| Method | Keep prompt builder. Add required design fields for market support (US/IN), data entitlements, India fixtures, policy class and capability status. Generated skills must pass review and human approval before registration; never auto-publish. |
| Data and fields | Idea spec with target market, data sources and entitlement IDs. |
| Integration | wrap_with_adapter, difficulty 1 of 5 |
| Output class | data |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| user_input | Entered or uploaded by the user | Same | Validation only |
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- Idea JSON with market IN and no fixture plan -> prompt requires India fixtures and capability status fields.
- Generated skill without human approval record -> not registered in Finbuzz registry.

### skill-idea-miner

Mines recent Claude Code session logs for repeated workflows and pain points via claude -p, then scores, deduplicates and merges skill ideas into a YAML backlog.

|  |  |
|---|---|
| Status | market_neutral |
| Method | Do not mine raw user logs. Run only on consented, redacted, tenant-scoped conversation excerpts with PII and account identifiers removed; keep Jaccard dedup (0.5) and backlog merge. Replace claude CLI subprocess with the platform's authorized inference path and budget controls. |
| Data and fields | Consented, redacted usage logs; existing skill registry for dedup. |
| Integration | reimplement, difficulty 3 of 5 |
| Output class | data |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| user_input | Entered or uploaded by the user | Same | Validation only |
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- Tenant without mining consent -> zero sessions read, empty candidates with reason.
- Log line containing a PAN or phone number -> redacted before any LLM call.
- Candidate with Jaccard >= 0.5 to an existing skill -> marked duplicate_of.

Blockers:
- Session logs contain user personal and financial data; mining needs consent and redaction.
- Unattended claude CLI use with subscription credentials is not a permitted product inference path.

### skill-integration-tester

Parses multi-skill workflows from CLAUDE.md and checks skill existence, naming conventions and producer-consumer field contracts, with optional dry-run fixtures.

|  |  |
|---|---|
| Status | market_neutral |
| Method | Keep the handoff concept, but validate against Finbuzz registry contracts (versioned schemas per market) and workflows/*.yaml manifests, using market-tagged artifacts and India fixtures. Contracts must come from producer schemas, not a hard-coded table. |
| Data and fields | Versioned producer/consumer schemas with market tags, India fixture artifacts. |
| Integration | reimplement, difficulty 2 of 5 |
| Output class | data |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- IN-tagged screener artifact feeding a US-only consumer -> handoff reported broken with market mismatch.
- Producer schema drops a required field -> handoff broken, detected from actual schema.

### stanley-druckenmiller-investment

Load the latest JSON reports of eight upstream regime and screener skills, compute a seven-component weighted conviction score, classify one of four Druckenmiller patterns and output an equity/bonds/alternatives/cash allocation and sizing limits.

|  |  |
|---|---|
| Status | equivalent_needed |
| Method | Keep the scorer, pattern classifier and allocation engine code. Rebuild all eight inputs on India data (NIFTY 500 breadth, NSE sector uptrend, India top detector, India macro regime from RBI/G-sec/INR/crude, FTD on NIFTY 50, India VCP/CANSLIM/theme screeners) and revalidate the weights (18/18/12/18/12/10/12) and zone cut-offs on India history before use. Map bonds to G-sec or gilt funds and alternatives to gold ETFs/SGBs; cash to liquid funds. Remove 'use leverage' guidance. |
| Data and fields | Eight India upstream JSON reports in the same schemas with as_of and market tags; historical series of each to backtest the composite. |
| Integration | wrap_with_adapter, difficulty 4 of 5 |
| Output class | commentary |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- Fixture with 5 required India reports, no optional -> weights redistribute over 5 components and output records 5/7 available
- market_top report with composite_score null -> run exits 1 (fail closed, as upstream)
- ftd report data_gap true -> bottom_confirmation 10 and state DATA_GAP
- Required report older than 72 h by as_of (not file mtime) -> refused

Blockers:
- Four of the five required inputs have no India implementation yet.

### stockbee-20pct-study

Build a durable model book of US stocks that moved +/-20% over a lookback window, classify catalyst and chart context, update 1-20 day forward outcomes and mine cohorts into edge hints.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep the event model, episode logic, forward outcomes and cohort rules. Replace universe with NSE EQ/BE series from licensed EOD, floors with INR turnover. Price bands censor moves: record band and lock status per event, compute outcomes from the first non-locked tradable bar, and group cohorts by band (5/10/20%) since a 20% one-day move is impossible on 5%/10% band stocks. Catalysts from exchange announcements (results, orders, QIP, promoter buying, SEBI action). Down-mover fades are research only (no overnight cash short). |
| Data and fields | Adjusted NSE EOD OHLCV with ISIN, series, daily price band and turnover; delisted/suspended history for backfill; exchange corporate announcements with timestamps; India market regime artifact. |
| Integration | wrap_with_adapter, difficulty 3 of 5 |
| Output class | commentary |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| news_search | Web search through the user's AI client; Upstox news | A licensed news API or vendor news feed | Rights and archive depth |
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- Stock on 5% band rising 5% at upper circuit for 4 straight days (+21.6% in 5 days) -> UP event flagged circuit_locked and 1d outcome entry deferred to first unlocked bar
- --max-symbols 300 on a 2000-symbol universe -> top 300 by turnover, not the first 300 alphabetically
- News row 'Board said record date fixed for dividend' -> no THEME_SYMPATHY label (upstream matches the substring 'ai' in 'said')
- Backfill without delisted symbols -> every record carries CURRENT_UNIVERSE_BACKFILL_SURVIVORSHIP_BIAS

Blockers:
- Licensed NSE EOD with price-band history and delisted securities not selected.

### stockbee-episodic-pivot-analyzer

Classifies catalyst events into episodic-pivot types by keyword, scores gap, volume, prior neglect, liquidity and risk from day-1 bars, and assigns states with momentum and PEAD handoffs.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep score structure, state machine and handoffs. Replace catalyst taxonomy with India events from exchange announcements (results, order wins, regulatory approvals such as USFDA/CDSCO for pharma, bulk/block deals, QIP, buyback, promoter action) each requiring a cited source. Recalibrate share and INR value tiers, market-cap bands (crore), price floor; gap and volume on adjusted NSE bars; circuit-locked day-1 bars marked not executable. |
| Data and fields | Corporate announcements feed with categories and timestamps, adjusted NSE daily bars 100 sessions, market cap INR, traded value, price bands. |
| Integration | overlay_needed, difficulty 3 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| fundamentals | Upstox | NSE or BSE corporate data, or a vendor by quote | No first-reported values with publication dates |
| news_search | Web search through the user's AI client; Upstox news | A licensed news API or vendor news feed | Rights and archive depth |
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |
| user_input | Entered or uploaded by the user | Same | Validation only |

Tests:
- Headline 'Board approved final dividend' -> not classified as FDA_EP (upstream regex maps 'approved' to fda_approval).
- USFDA approval announcement for a pharma company with source link -> FDA_EP with citation.
- Day-1 bar locked at upper circuit -> state not ACTIONABLE, reason circuit_locked.

Blockers:
- India catalyst taxonomy and announcement feed not yet defined or licensed.

### stockbee-exhaustion-hammer-screener

Screens for Stockbee exhaustion-hammer reversals after a pullback in a prior-momentum stock and labels close-buy candidates with stop and risk.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep hammer geometry, pullback window (6-35%), stop and risk logic. Replace liquidity floors with INR traded-value and price floors calibrated on NSE, exclude T2T/ASM/GSM series, use completed bars only, treat locked circuit bars (zero range) as non-signals, handle gap-down through lower band. Holder-count bonus replaced by shareholding-category proxy or dropped. |
| Data and fields | Completed NSE daily OHLCV, traded value, price-band and surveillance flags, market cap INR, optional shareholding. |
| Integration | overlay_needed, difficulty 3 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| quotes | Upstox | NSE delayed or real-time licence | No affordable licensed real-time display |
| fundamentals | Upstox | NSE or BSE corporate data, or a vendor by quote | No first-reported values with publication dates |
| ownership | Upstox shareholding | BSE shareholding feed, or NSE corporate data | Quarterly only, so not a 13F equivalent. Filing dates needed |
| user_input | Entered or uploaded by the user | Same | Validation only |

Tests:
- Close 8% above the 20-day high -> fails pullback gate (upstream abs() bug must not pass it).
- Lower-circuit bar with high == low -> not a hammer, reason locked_circuit.
- Intraday quote override at 11:00 IST -> volume compared with time-of-day pro-rated average or rejected, not with full-day 20d average.

Blockers:
- Surveillance (ASM/GSM) and price-band data source not yet licensed.

### stockbee-momentum-burst-screener

Screens for Stockbee day-1 momentum bursts (4% or $0.90 breakout on volume out of a tight 3-20 day base) and grades ACTIONABLE_DAY1 candidates with stop and risk.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep base detection (3-20 days, width <= 15%) and risk cap logic. Replace absolute $0.90 and 9M-share triggers with ATR- or percent-scaled and INR traded-value triggers calibrated on NSE history; INR price and market-cap floors; XNSE freshness. Exclude locked-circuit bars (close at high with no tradable range), 5/10/20% band stocks hitting band, T2T/ASM/GSM series. |
| Data and fields | Completed NSE daily OHLCV, traded value, ATR, price-band and surveillance flags, market cap INR, NSE calendar. |
| Integration | overlay_needed, difficulty 3 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| quotes | Upstox | NSE delayed or real-time licence | No affordable licensed real-time display |
| fundamentals | Upstox | NSE or BSE corporate data, or a vendor by quote | No first-reported values with publication dates |
| user_input | Entered or uploaded by the user | Same | Validation only |

Tests:
- INR 150 stock moving +0.9 INR (0.6%) -> no breakout; upstream $0.90 rule would fire.
- Upper-circuit locked bar at +20% -> flagged not_executable, not ACTIONABLE_DAY1.
- Last bar two sessions old with --max-bar-age-sessions 0 on XNSE calendar -> rejected stale.

Blockers:
- India trigger thresholds need calibration on point-in-time NSE history.

### stockbee-setup-fluency-trainer

Builds a model book of Stockbee-style setups, matures their forward outcomes from prices, tags results and runs a blind decision-replay drill.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep the tag rules, promotion gates and write-once replay ledger. Replace prices with adjusted NSE EOD, Asia/Kolkata 15:30 close, NSE holiday calendar, instrument_id keys. Model gap-through-stop fills and circuit limits. Recalibrate tag thresholds (STRONG_WINNER MFE>=12/ret>=8 etc.) on Indian cohorts. |
| Data and fields | Adjusted INR OHLC, exchange calendar, circuit band data, screener candidates from Indian setup scanners. |
| Integration | wrap_with_adapter, difficulty 3 of 5 |
| Output class | calculation |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| user_input | Entered or uploaded by the user | Same | Validation only |

Tests:
- Capture at 15:45 IST Friday before an NSE holiday Monday -> reveal date is Tuesday.
- Gap-down open below stop -> stop-hit fill at open, not at stop.
- Missing bar on horizon day -> record marked incomplete, not silently extended.

### strategy-pivot-designer

Track backtest-expert evaluations per strategy, detect stagnation (plateau, overfitting proxy, cost defeat, tail risk) and propose structurally different pivot drafts by inversion, archetype switch or objective reframe.

|  |  |
|---|---|
| Status | market_neutral |
| Method | Keep trigger logic and archetype catalogue. Make cost_defeat use computed India net costs instead of the self-declared slippage flag, tag short/market-neutral archetypes as F&O or SLB only, and stamp drafts with run as_of and market. Pivot drafts must re-enter the full India validation, not just backtest-expert. |
| Data and fields | A11 eval history from India backtests; A8 source drafts; instrument F&O/SLB eligibility. |
| Integration | wrap_with_adapter, difficulty 2 of 5 |
| Output class | commentary |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- Three evals with scores 52, 53, 52 -> improvement_plateau trigger and recommendation pivot
- Eval with profit_factor null and status not NO_LOSSES -> review_required, no pivots generated
- statistical_pairs pivot on two non-F&O stocks -> marked not executable in India cash market

### technical-analyst

Analyzes user-supplied weekly chart images into trend, levels and probabilistic scenarios, and in contrarian mode runs a deterministic weekly key-reversal, failed-extreme and failed-breakout check with a continuation veto on FMP data.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep the pure weekly module (scripts/weekly_price_action.py) unchanged: ISO Monday-Sunday weeks, strict inequalities, as-of truncation all work for NSE. Replace price source with adjusted NSE/MCX daily bars by Indian symbol, INR labels, IST as-of. Chart mode: require visible symbol, exchange and timeframe and cross-check levels against data before publishing; vision output is commentary only. |
| Data and fields | Adjusted daily NSE/BSE/MCX OHLC for 60+ weeks, symbol mapping, crowding report for contrarian mode, chart images supplied by user. |
| Integration | wrap_with_adapter, difficulty 3 of 5 |
| Output class | commentary |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| chart_image | Image supplied by the user, or a chart drawn from our own data | Same | Vision model accuracy on Indian charts is untested |
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- Synthetic NIFTY weekly series with new 13-week high then close below prior week low -> key_reversal CONFIRMED for CROWDED_LONG.
- As-of on a Wednesday -> current ISO week excluded; Diwali-shortened prior week still counted as complete.
- Chart image level disagrees with data by > 1 tick -> conservative disagreement rule keeps NOT_CONFIRMED.

### theme-detector

Detects hot and cold market themes by combining FINVIZ industry performance, ETF and stock momentum, uptrend breadth and lifecycle scoring, with optional LLM narrative confirmation.

|  |  |
|---|---|
| Status | equivalent_needed |
| Method | Keep heat (35/20/25/20) and lifecycle scoring math. Reimplement the data layer: India sector/theme taxonomy (NSE indices and industry classification plus curated themes), native performance aggregates, NSE sectoral/thematic indices instead of US ETFs, breadth recomputed from entitled bars, INR liquidity floors, India P/E baseline. Narrative confirmation uses cited India sources. |
| Data and fields | Industry classification per stock, NSE sectoral and thematic index series, stock bars and market caps, breadth recomputed per sector, India news search with citations. |
| Integration | reimplement, difficulty 5 of 5 |
| Output class | commentary |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| quotes | Upstox | NSE delayed or real-time licence | No affordable licensed real-time display |
| fundamentals | Upstox | NSE or BSE corporate data, or a vendor by quote | No first-reported values with publication dates |
| sector_taxonomy | NSE Indices public classification for reference, plus own theme tags | Own taxonomy, or a licensed classification | Right to redistribute the mapping |
| breadth_csv | Computed by Finbuzz from end-of-day prices and an index universe | Same, from licensed data | Inherits the price and constituent gaps |
| news_search | Web search through the user's AI client; Upstox news | A licensed news API or vendor news feed | Rights and archive depth |
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- Defence theme with 15 constituents up 12% over 1 month -> appears in hot themes with constituents in INR, no US ETF tickers.
- No FINVIZ/Yahoo/GitHub host is called in India mode (network egress test).
- History file absent -> run succeeds and writes a new history in tenant storage.

Blockers:
- No licensed India theme or industry taxonomy and no ETF-equivalent breadth source chosen.

### trade-hypothesis-ideator

Turns a market-data and journal bundle into ranked, falsifiable hypothesis cards and optional strategy YAML exports for the edge pipeline.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep card schema, guardrails and ranking weights (code only weights LLM-supplied scores). Replace default universe with an NSE universe from the instrument master (e.g. index constituents plus INR liquidity floor), INR account, Asia/Kolkata, Indian cost model (brokerage, STT, exchange and stamp charges as a versioned table needing review). Enforce point-in-time evidence so no post-date data leaks into cards. |
| Data and fields | PIT market observations, Indian index constituents, liquidity stats in INR, consented journal snippets, cost table. |
| Integration | wrap_with_adapter, difficulty 3 of 5 |
| Output class | commentary |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |
| user_input | Entered or uploaded by the user | Same | Validation only |

Tests:
- Market=IN bundle -> exported strategy universe is NSE, currency INR, timezone Asia/Kolkata.
- Evidence dated after the bundle as_of -> rejected as leakage.
- Exported strategy without cost table -> validation error, not zero commission.

### trade-performance-coach

Scores closed trades against plan (size, stop, heat, loss streak, journal sentiment) and produces coaching flags and next-session rules.

|  |  |
|---|---|
| Status | market_neutral |
| Method | Keep R-based scoring and rule set. Add adapter from Finbuzz trade/thesis tables (planned vs actual, partial exits, charges) and consent gate for journal and psychology text. Hindi/Hinglish journal text needs reviewed classifiers or LLM tagging with human review. |
| Data and fields | Planned risk, actual fills, partial exits, charges, consented journal entries. |
| Integration | wrap_with_adapter, difficulty 2 of 5 |
| Output class | commentary |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |
| user_input | Entered or uploaded by the user | Same | Validation only |

Tests:
- Actual size 1.3x planned -> size-discipline warning (tolerance 1.25x).
- Four consecutive losses -> COOL_DOWN rule emitted.
- Journal text 'exited after stop loss' -> no revenge_trade tag.
- User without journal consent -> journal fields ignored and report says so.

Blockers:
- Journal and psychology notes are sensitive personal data.

### trader-memory-core

File-based thesis lifecycle store: ingests screener outputs into YAML thesis records, tracks IDEA to CLOSED transitions, positions, reviews and postmortems.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep the lifecycle state machine, status_history ledger, fingerprint dedup and ingest adapters. Replace file store with tenant-scoped PostgreSQL tables (tenant_id, user_id, account_id on every row) and row locks in place of flock. Add market, exchange, ISIN/instrument_id, currency INR, lot size and multiplier for F&O, fees/STT/charges fields, Asia/Kolkata session dates. Keep YAML import/export for upstream compatibility. Recalibrate nothing numeric; holding period should count exchange sessions as well as calendar days. |
| Data and fields | Instrument master (ISIN, NSE/BSE symbol, segment, lot size), INR EOD prices adjusted for splits/bonuses, broker fills with charges, exchange session calendar. |
| Integration | reimplement, difficulty 4 of 5 |
| Output class | calculation |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |
| user_input | Entered or uploaded by the user | Same | Validation only |
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |

Tests:
- Ingest a kanchi-dividend-sop row for M&M (NSE) -> thesis created with instrument_id/ISIN, currency INR; no symbol-regex rejection.
- Two tenants register same ticker/type/date -> two distinct theses, no ID collision or cross-tenant read.
- Close a NIFTY futures thesis with lot size and multiplier from the instrument master, in INR -> P&L in INR net of recorded charges; USD guard not triggered.
- Postmortem after a 1:1 bonus issue -> MAE/MFE computed on consistently adjusted entry and prices.

Blockers:
- Schema has no tenant, user, account, market, exchange, ISIN, currency or fee fields; additionalProperties false blocks extension in place.
- Lot sizes and contract specs for NSE F&O must come from an entitled instrument master.

### trading-skills-navigator

Keyword-routes a natural-language trading goal to a recommended workflow, skillset, API profile and setup path using a metadata snapshot of skills-index and workflows.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep keyword routing core and benchmark harness. Extend snapshot with market support, entitlement requirements and capability status (mapped, runnable, verified, India-adapted, India-verified) and route by user market and entitlements; show blockers instead of routing to US-only skills for Indian users. Add Indian-English/Hindi intent phrases to the benchmark. |
| Data and fields | Registry with per-skill market support, capability status, entitlements; user market and entitlement profile. |
| Integration | wrap_with_adapter, difficulty 2 of 5 |
| Output class | data |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| user_input | Entered or uploaded by the user | Same | Validation only |
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- Query 'dividend stocks for Indian portfolio' with market IN -> routes to India-adapted dividend workflow or shows blocker, never US-only Kanchi route silently.
- User without paid data entitlement and --no-api -> only no-API IN-verified workflows recommended.
- Benchmark with India intents -> selected_accuracy reported per market.

### uptrend-analyzer

Score US market participation breadth (0-100) from Monty's Uptrend Ratio Dashboard CSVs across five components with exposure zones.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep calculators and scorer. Generate the two CSVs in the same schema from NSE stocks with the documented uptrend rule (price > SMA20, > SMA200, SMA50 > SMA200, 30% above 52W low, 4-week up) and INR base filters, using NIFTY sector/industry groups. Recalibrate bands and regroup sectors; Indian history can be longer than the upstream 2023+ window. Add weight redistribution for unavailable components. |
| Data and fields | Adjusted NSE EOD bars for the eligible universe with point-in-time listing status; sector taxonomy; Finbuzz-generated timeseries and sector summary CSVs. |
| Integration | wrap_with_adapter, difficulty 3 of 5 |
| Output class | calculation |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| breadth_csv | Computed by Finbuzz from end-of-day prices and an index universe | Same, from licensed data | Inherits the price and constituent gaps |
| sector_taxonomy | NSE Indices public classification for reference, plus own theme tags | Own taxonomy, or a licensed classification | Right to redistribute the mapping |

Tests:
- India timeseries fixture with latest all-ratio 0.42 and trend up, slope > 0 -> market_breadth score in the 70-89 band (pre-recalibration) and NSE labels
- sector_summary missing -> fallback built from timeseries and coverage verdict 'partial' reported
- All CSVs unreachable -> run exits non-zero (no composite 50 published)

Blockers:
- Generator code for the uptrend CSVs is not in this repo; only the rule is documented.
- Point-in-time NSE universe data source not selected.

### us-market-bubble-detector

Score US bubble risk (0-15) from six user-supplied quantitative indicators and three strict qualitative adjustments (Minsky/Kindleberger v2.1).

|  |  |
|---|---|
| Status | equivalent_needed |
| Method | Retain the US model unchanged for US. Build a separate India variant, recalibrated: NSE index-option PCR (proxy), India VIX with NIFTY 52-week high distance, NSE margin trading facility and broker margin funding growth, mainboard vs SME IPO counts with subscription multiples and listing gains (SEBI/NSE data), NIFTY 500 % above 50DMA, NIFTY 3-month return percentile, NIFTY P/E vs history, demat account growth as a measurable retail-penetration signal, and bank/NBFC credit growth (RBI DBIE) as a candidate credit indicator. Compute indicator scores in code, not by the LLM. |
| Data and fields | NSE option chain PCR; India VIX; NSE MTF statistics; SEBI/NSE IPO data incl. SME; NSE index P/E; CDSL/NSDL demat counts; RBI DBIE bank/NBFC credit growth (candidate); Finbuzz NIFTY 500 breadth. Availability and rights of each are unverified. |
| Integration | reimplement, difficulty 4 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| user_input | Entered or uploaded by the user | Same | Validation only |
| news_search | Web search through the user's AI client; Upstox news | A licensed news API or vendor news feed | Rights and archive depth |
| options | Upstox option chain | NSE derivatives end-of-day, or a vendor with exchange approval | Historical chains |
| macro | MoSPI API; RBI downloads by hand | Same sources once terms are confirmed | Release times and revisions |
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |

Tests:
- India inputs: PCR 0.65, India VIX 11 at 2% from NIFTY high, MTF +25% YoY at all-time high -> 2+2+2 points from the India thresholds computed in code
- SME IPO surge with mainboard IPOs normal -> IPO heat scored per the defined SME rule, not merged silently
- Score JSON with value 3 for a 0-2 indicator -> rejected (keep upstream validation)

Blockers:
- India thresholds and indicator mappings have no calibration evidence.
- Output recommends profit-taking and short selling, which needs the SEBI advice gate.

### us-stock-analysis

Knowledge-only LLM workflow that web-searches US company data and writes fundamental, technical, comparison or full investment reports with Buy/Hold/Sell ratings and target prices.

|  |  |
|---|---|
| Status | equivalent_needed |
| Method | Keep the analysis framework and report structure. Replace sources with exchange filings (results, annual reports, shareholding, announcements), Ind AS consolidated versus standalone, India peers by industry, INR crore formatting, cited primary sources with dates. Ratings, target prices and allocation suggestions are research-analyst output under SEBI rules and must be removed or gated behind an approved compliance mode. |
| Data and fields | Exchange filings and announcements, audited financials (Ind AS), shareholding pattern, quotes, peer set, news with citations. |
| Integration | reimplement, difficulty 4 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| news_search | Web search through the user's AI client; Upstox news | A licensed news API or vendor news feed | Rights and archive depth |
| fundamentals | Upstox | NSE or BSE corporate data, or a vendor by quote | No first-reported values with publication dates |
| filings | Exchange announcement pages, read by hand | BSE or NSE announcement feeds | No licensed low-cost feed; scraping is not allowed |
| quotes | Upstox | NSE delayed or real-time licence | No affordable licensed real-time display |
| user_input | Entered or uploaded by the user | Same | Validation only |

Tests:
- Request 'full report on TCS' -> every figure carries source and date; no Buy/Hold/Sell or target price unless compliance mode enabled.
- Company with standalone and consolidated results -> report states which basis and does not mix them.
- Peer comparison uses India listed peers, not US ADRs.

Blockers:
- Ratings and target prices are regulated research-analyst output in India.
- Licensed India fundamentals and filings access not selected.

### value-dividend-screener

Screens for high-yield value dividend stocks (yield, P/E, P/B, 3-year dividend/revenue/EPS growth, payout and balance-sheet health) and ranks them by a composite score.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep the staged pipeline, zero-result reason codes and fail-closed data checks. Replace FINVIZ/FMP universe with a native NSE screener on the instrument master; INR market-cap bands. Aggregate dividends on Indian FY with interim/final/special labels and bonus/split adjustment. Use sector modules for banks/NBFCs/insurers (no D/E or current ratio). Choose standalone vs consolidated basis explicitly. Recalibrate yield, P/E, P/B and growth cut-offs to Indian distributions; flag PSU and holding-company yield traps for review. |
| Data and fields | INR quotes, P/E and P/B from Ind AS statements with basis flag, 3-4 years revenue/EPS, FY dividend history, corporate actions, sector taxonomy, liquidity. |
| Integration | reimplement, difficulty 3 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| quotes | Upstox | NSE delayed or real-time licence | No affordable licensed real-time display |
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| fundamentals | Upstox | NSE or BSE corporate data, or a vendor by quote | No first-reported values with publication dates |
| dividends | Upstox corporate actions | BSE corporate actions feed, or NSE corporate data | Regular versus special dividend labelling is unconfirmed |

Tests:
- NBFC with D/E 5 -> not failed on D/E; routed to NBFC metrics.
- Company reporting consolidated and standalone EPS -> output records which basis was used for P/E.
- Universe of zero after filters -> reason code returned, exit not treated as success with empty data.

Blockers:
- Indian fundamentals vendor (Ind AS, standalone/consolidated) not selected or licensed.

### vcp-screener

Screens a universe for Minervini trend-template stocks forming volatility contraction patterns and scores pivot, contractions, volume dry-up and relative strength.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep pattern geometry, trend template (7 criteria, pass >= 85) and scoring. Replace universe with point-in-time NIFTY 500 or liquid NSE EQ series, benchmark NIFTY 500, liquidity floor as INR median traded value, corporate-action-adjusted bars. Flag circuit-hit days that distort ATR and volume. Rank RS against the whole universe, date-aligned. |
| Data and fields | Adjusted NSE daily OHLCV 260+ sessions, traded value, constituents history, NIFTY 500 series, band and circuit flags. |
| Integration | wrap_with_adapter, difficulty 3 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| quotes | Upstox | NSE delayed or real-time licence | No affordable licensed real-time display |
| index_constituents | None, synthetic fixtures | NSE Indices, by quote | Blocked. Historical membership price and depth unknown |

Tests:
- Stock with 1:5 split inside base -> contractions computed on adjusted bars; no false 80% drop.
- Liquidity filter uses 50-day median traded value in INR, not single-session volume.
- RS percentile for a stock is identical whether 20 or 500 candidates pass prefilter (universe-wide ranking).

### vcp-intraday-entry

Checks completed 5-minute bars against a frozen breakout plan and signals a VCP pivot entry when close crosses the pivot with strong close location and same-slot relative volume.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep rule logic (completed-bar cross, close location >= 0.60, RVOL >= 1.5 vs median same-slot of 20 full sessions, stop cap <= 8%). Parametrize venue and session length (XNSE 09:15-15:30, 6h15m), handle pre-open call auction volume in the first bar, tick from instrument master, reject locked upper-circuit bars (high == low), allow '&' in symbols. Output alert only; no order permission. |
| Data and fields | Completed 5-minute NSE bars for 21+ sessions, special-session calendar, tick sizes, price bands, frozen plan from breakout-trade-planner. |
| Integration | overlay_needed, difficulty 3 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| intraday | Upstox; Dhan for 5 years | NSE delayed snapshot, or TrueData / Global Datafeeds with exchange approval | Real-time starts around Rs 25,50,000 a year |
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- 20 normal NSE sessions of 75 five-minute bars -> reference set fills and RVOL computes (upstream 6h30m filter would find none).
- Muhurat or half-day session excluded from same-slot reference.
- Pivot cross on 09:15 bar containing pre-open volume -> RVOL computed per policy flag, documented.
- Locked upper-circuit bar -> no signal, reason not_executable.

Blockers:
- Intraday NSE bar redistribution and alert display rights need verification.

### weekly-performance-digest

Reads closed theses from the trader-memory-core state directory and produces a weekly win-rate, expectancy, R-multiple and pattern digest.

|  |  |
|---|---|
| Status | adaptable |
| Method | Keep metric definitions but compute from the tenant thesis tables, net of charges, with INR formatting (lakh/crore display optional), Asia/Kolkata week bounds and NSE session calendar. Use the R basis from the initial stop, not the current stop. Add benchmark (e.g. Nifty 50) comparison. |
| Data and fields | Closed trades with fills, charges and partial exits from Finbuzz memory store; benchmark index EOD. |
| Integration | reimplement, difficulty 2 of 5 |
| Output class | calculation |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| upstream_artifacts | Output of earlier Finbuzz steps | Same | Inherits the gaps of the producing skill |

Tests:
- Trade exited Friday 2026-12-11 at 15:20 IST counts in the week ending 2026-12-11, not shifted by UTC.
- Two winners and one CLOSED trade lacking P&L -> win rate 2/2 plus data-gap warning, not 2/3.
- Win of Rs 1,000 gross with Rs 1,200 charges -> counted as a loss net of costs.

### us-undervalued-growth-screener

Checkpointed GARP pipeline over NYSE/Nasdaq/NYSE American: universe audit by market-cap bands, FY1-normalized forward valuation, deterministic broad screen, lane-sampled deep dives with primary-source underwriting and a prepublish audit bundle.

|  |  |
|---|---|
| Status | equivalent_needed |
| Method | Keep the checkpoint/run-state design, runtime fingerprinting, FY1-only forward basis (no FY2 substitution), attempted-vs-resolved enrichment, deterministic broad screen, prepublish audit and lane sampling. Replace exchange universe with NSE (then BSE) equities from the instrument master; INR cap bands and ADV floors recalibrated for Indian small/midcaps; SEC filings with NSE/BSE filings and annual reports; FMP estimates with an entitled Indian consensus source on the same fiscal basis (Apr-Mar FY). Add standalone vs consolidated choice, promoter pledge and dilution evidence, and crore/lakh unit normalization. Recalibrate upside and stress hurdles. |
| Data and fields | Instrument master, INR quotes/EOD, Ind AS financials (standalone and consolidated), FY1 consensus estimates with dates, corporate actions, exchange filings, sector taxonomy, shareholding/pledge data. |
| Integration | reimplement, difficulty 5 of 5 |
| Output class | security_opinion |

| Need | Private source | Commercial source | Gap |
|---|---|---|---|
| quotes | Upstox | NSE delayed or real-time licence | No affordable licensed real-time display |
| eod_prices | Upstox | NSE end-of-day licence, plus BSE bhavcopy redistribution | Adjustment method. Whether MCP counts as a display medium or a feed is unknown |
| fundamentals | Upstox | NSE or BSE corporate data, or a vendor by quote | No first-reported values with publication dates |
| estimates | None | Unknown, ask vendors | Blocked |
| corporate_actions | Upstox | BSE corporate actions feed, or NSE corporate data | Mergers and demergers not seen in Upstox |
| filings | Exchange announcement pages, read by hand | BSE or NSE announcement feeds | No licensed low-cost feed; scraping is not allowed |
| macro | MoSPI API; RBI downloads by hand | Same sources once terms are confirmed | Release times and revisions |
| sector_taxonomy | NSE Indices public classification for reference, plus own theme tags | Own taxonomy, or a licensed classification | Right to redistribute the mapping |
| news_search | Web search through the user's AI client; Upstox news | A licensed news API or vendor news feed | Rights and archive depth |

Tests:
- Universe build for market=IN -> only NSE/BSE equity segment instruments, no US exchange codes accepted.
- Estimate for FY ending March 2027 vs actuals for FY ending March 2026 -> FY1 resolved on Indian fiscal basis; no FY2 substitution.
- Revenue reported in crore and estimate in lakh -> normalized to one unit before P/E; mismatch flagged if units missing.
- Run rerun with different runtime fingerprint -> prior checkpoints rejected.

Blockers:
- No entitled Indian consensus estimates source; FMP India coverage unverified.
- Primary-source underwriting depends on exchange filing access.

