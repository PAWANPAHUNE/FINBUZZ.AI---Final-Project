# Upstream audit: claude-trading-skills

Pinned commit `314ee8b3d4a604d0440cb7c068f694ed18471706` (MIT, tradermonty/claude-trading-skills). Audit date 2026-12-14 to 2026-12-15. Task FB-001. This file is generated in part from [capabilities.json](../coverage/capabilities.json); the per-skill evidence is in [docs/coverage/skills/](../coverage/skills/).

## 1. What was and was not done

- The upstream tree was cloned into an isolated folder and every one of its 3,891 files was classified ([upstream-files.csv](../coverage/upstream-files.csv); 0 unmapped).
- Skill records (81) and non-skill records were written by reading the code. Upstream code was **not** run for the audit except the offline test suites below and experiment E1.
- The audit agents read upstream text as data. Claims carry `path:line` references in the records; I spot-checked a sample, not every one.
- Nothing here is India-verified. No Indian data source is licensed or tested (see [india-providers.md](india-providers.md)).

## 2. Inventory

| Item | Count |
|---|---|
| Files | 3,891 |
| Skills | 81 (63 production, 15 beta, 3 experimental) |
| Workflows | 14 |
| Skillsets | 6 |
| Plugin bundles | 4 |
| Agents | 2 |
| Commands | 2 |
| Maintainer tools | 14 groups |
| Capabilities in the ledger | 123 |

Files by kind:

| File kind | Files |
|---|---|
| bundle-copy | 974 |
| skill-test | 654 |
| example | 542 |
| skill-script | 445 |
| documentation | 305 |
| skill-reference | 270 |
| maintainer-tool | 264 |
| skill-package | 81 |
| skill-instructions | 81 |
| skill-dependencies | 77 |
| skill-asset | 60 |
| maintainer-config | 35 |
| ci | 21 |
| bundle-manifest | 14 |
| workflow | 14 |
| skill-interface-metadata | 11 |
| skillset | 6 |
| environment | 5 |
| skill-doc | 5 |
| skill-schema | 5 |
| maintainer-schedule | 4 |
| skill-example | 4 |
| skill-prompt | 3 |
| agent | 2 |
| command | 2 |
| state-template | 2 |
| legal | 1 |
| asset | 1 |
| errata | 1 |
| registry | 1 |
| skill-config | 1 |

**Reconciliation with the spec baseline (§0):** all counts match. Bundle copies (974 files) are byte-identical to their canonical skill files (0 differ), and 81 packages were compared with no differences.

**Correction to an early statement:** the 11 files named `agents/openai.yaml` inside skill folders are display-name and default-prompt metadata for a user interface, not agents. The two upstream agents are the only agents.

## 3. Baseline tests

*Superseded 2026-12-17: see the rerun below.* All 82 test suites listed by the upstream test matrix pass in an offline sandbox: 20,461 tests passed, 5 skipped, 0 failed ([results](../coverage/baseline/results.tsv)). The first run had 2 failing suites; both were caused by my sandbox blocking temporary folders and pass once they are writable (162 tests in position-sizer; 5,498 in the repository scripts). The tests check upstream's own behaviour on US assumptions; they say nothing about India. **Isolation limits of this run** (Codex review, finding 2): the sandbox profile denied network access except to localhost and Unix sockets, and allowed writes inside the whole baseline folder, which also held the profile, the virtual environment and the result file, and allowed most host reads. Test code could therefore in principle have changed its own profile or results. Nothing suggests it did, but the run is evidence that upstream's suites pass, not proof of containment. The runner has since been revised ([run.sh.txt](../coverage/baseline/run.sh.txt): profile and runner outside the writable area, abort if the network probe does not fail, one result per suite). **A rerun with the revised runner is outstanding (backlog B-86)**; until then the 82/82 figure rests on the original run.

**Rerun 2026-12-17 under enforced isolation (closes B-86):** see [baseline/README.md](../coverage/baseline/README.md). The first two profiles let outbound connects through, so the 2026-12-14 run was not network-isolated; that is fixed and the probe now aborts the run if it is not blocked. Result: 80 of 82 suites pass strictly; `position-sizer` and `repo-scripts` fail only because of write denials and pass in a writable copy with the network still denied. Combined: 20,460 passed, 0 failed, 6 skipped (reasons recorded). The statement above that the run was uncontained stands for the old run only.

## 4. How skills need to be integrated

| Integration class | Skills | Meaning |
|---|---|---|
| wrap_as_is | 3 | Runs unchanged; only inputs and outputs are wrapped |
| wrap_with_adapter | 40 | Upstream calculation kept; a Finbuzz adapter feeds data and renders the output |
| overlay_needed | 20 | A versioned overlay changes upstream code that cannot be separated from US assumptions |
| reimplement | 18 | Finbuzz reimplements the behaviour (LLM-led, or the US method has no Indian equivalent) |

Difficulty (1 easy, 5 hardest, a judgement made per skill):

| Difficulty | Skills |
|---|---|
| 1 | 3 |
| 2 | 23 |
| 3 | 37 |
| 4 | 14 |
| 5 | 4 |

Engine type:

| Engine | Skills |
|---|---|
| deterministic | 56 |
| mixed | 18 |
| llm | 7 |

Output class under the policy gate ([regulatory-gates.md](regulatory-gates.md) §10):

| Output class (policy gate) | Skills |
|---|---|
| security_opinion | 29 |
| commentary | 22 |
| calculation | 20 |
| data | 10 |

India adaptation status:

| India status | Skills |
|---|---|
| adaptable | 42 |
| equivalent_needed | 21 |
| market_neutral | 13 |
| proxy_only | 3 |
| not_applicable | 2 |

## 5. Data the skills need

| Data need | Skills needing it |
|---|---|
| upstream_artifacts | 43 |
| eod_prices | 35 |
| user_input | 31 |
| fundamentals | 18 |
| quotes | 17 |
| news_search | 13 |
| sector_taxonomy | 9 |
| macro | 8 |
| dividends | 7 |
| index_constituents | 6 |
| breadth_csv | 6 |
| earnings_calendar | 5 |
| corporate_actions | 4 |
| chart_image | 4 |
| intraday | 4 |
| ownership | 3 |
| filings | 3 |
| options | 3 |
| estimates | 2 |
| futures_positioning | 1 |
| crypto | 1 |

Experiment E1 ([ADR-001](../decisions/ADR-001-upstream-integration.md)): the unmodified VCP screener ran against a local data gateway serving synthetic Indian prices. Without a benchmark alias it failed closed (0 of 12 evaluable); with one it evaluated 12 of 12 and produced US-labelled output (dollar signs, S&P 500 labels, US chart links). This is the evidence for the "wrapper, not fork" decision.

## 6. Cross-cutting findings

| Finding | Effect on Finbuzz |
|---|---|
| The vendored `_market_calendar.py` is the same file in 12 skills and knows no Indian exchange | One NSE and BSE calendar adapter serves all of them |
| Several symbol checks reject `&` (M&M) or rewrite `.`, which breaks Indian tickers | Key every record by an instrument id (ISIN), not a ticker string |
| The FMP data client differs in every skill | India data is supplied per skill through the adapter, as files or a local gateway |
| Fixed US thresholds throughout (dollar prices, 9 million share volumes, S&P-based ratios) | Each threshold needs Indian recalibration; uncalibrated results must be labelled |
| Reports stamp naive local time or `America/New_York` | A market profile must supply the time zone and session |
| Missing data is handled four different ways (neutral 50, zero, reweighting, fail-open) | One missing-data rule in the policy layer |
| Output files carry no market field | Results from different markets can be mixed unless the wrapper adds one |
| Five skills read CSVs produced by code not in the repository; their rights are unconfirmed | Replace with Finbuzz-generated data or obtain written permission |
| `trader-memory-core` is a shared file store read without locks and has no tenant, market, ISIN or currency fields | Replaced by tenant-scoped storage; the upstream format is imported, not shared |
| Some steps are done by the language model (event scans, SEC and IR lookups, economic calendar impact) | Unattended runs need data adapters, not model lookups |
| `skill-integration-tester` runs a reviewed skill's own tests; `idea-miner` sends unredacted session logs to `claude -p` | Both run only in the sandbox, with consent and redaction |

## 7. Defects found in upstream

24 defects were recorded with a code location. They are upstream's, found by reading; the fix list belongs to upstream or to a Finbuzz overlay. None has been reproduced by a test yet.

| Skill | Defect (path:line from the record) |
|---|---|
| backtest-expert | No OOS, survivorship, look-ahead or cost-table check; red flags are heuristics only (scripts/evaluate_backtest.py:222-299) |
| cot-contrarian-detector | --as-of filters on report (position) date, not Friday release date: look-ahead of up to 3 days (scripts/screen_cot_crowding.py:342-344) |
| crypto-regime-analyzer | Series keyed by symbol, so duplicate symbols collide (scripts/data_client.py:334) |
| edge-hint-extractor | News rows with unparseable or missing timestamps bypass the as-of filter, a look-ahead path (scripts/build_hints.py:138-140) |
| exposure-coach | Zero inputs give composite 50 with no haircut -> 50% ceiling, REDUCE_ONLY (scripts/calculate_exposure.py:394-395, 413): fail-open |
| ftd-detector | market-top-detector has its own FTD rule (gain >= 1.5%, days 4-7; market-top-detector/scripts/scorer.py:472-478) that disagrees with this skill's 1.25%, days 4-10 |
| ibd-distribution-day-monitor | Field market_below_21ema_or_50ma actually requires below both (scripts/ibd_monitor.py:211-212) vs SKILL.md:60 'or' |
| kanchi-dividend-review-monitor | bool('false') is truthy, so string flags misfire (kanchi-dividend-review-monitor/scripts/build_review_queue.py:71, 267, 325). |
| market-news-analyst | Formula says Impact = Price x Breadth + Forward modifier (SKILL.md:142) but worked examples multiply by 1.25 (references/impact_assessment_framework.md, Example Calculations) |
| news-reaction-failure-analyzer | Default --window-days 10 calendar days holds at most 9 weekday sessions; 3 non-overlapping 3-day clusters with complete windows fit only on holiday-free Thursday/Friday as-of dates, so the default often cannot reach --min-events 3 (scripts/analyze_news_reaction.py:84, 637; scripts/reaction_math.py:61, 82) |
| sector-analyst | top_half [:n//2+1] and bottom_half [n//2:] overlap, so the middle sector is both leader and laggard (scripts/analyze_sector_rotation.py:377-378) |
| sector-analyst | Freshness fail-open: fetch failure returns None and run continues (scripts/analyze_sector_rotation.py:198-199, 733-734); age uses local date.today() calendar days (:212-213) |
| signal-postmortem | CLI never supplies regime_at_exit so it is always UNKNOWN and REGIME_MISMATCH is unreachable (signal-postmortem/scripts/postmortem_recorder.py:105, 134, 234-241, 325). |
| signal-postmortem | batch signal_id not sanitized (path/overwrite risk); missing id becomes pm_unknown (signal-postmortem/scripts/postmortem_recorder.py:142, 501) while manual mode validates (signal-postmortem/scripts/postmortem_recorder.py:203). |
| skill-integration-tester | Contracts are hard-coded dicts (SKILL_CONTRACTS, HANDOFF_CONTRACTS) compared with each other, not with real skill outputs (skill-integration-tester/scripts/validate_workflows.py:68, 174, 324-341); drift goes undetected. |
| stockbee-setup-fluency-trainer | model book rewritten non-atomically and unlocked (stockbee-setup-fluency-trainer/scripts/build_model_book.py:289-298). |
| stockbee-setup-fluency-trainer | summary hard-codes 5-day horizon even when other horizons set (stockbee-setup-fluency-trainer/scripts/build_model_book.py:664-669 vs 603). |
| trade-performance-coach | regex after.*loss matches 'after stop loss' -> revenge_trade false positive (trade-performance-coach/scripts/review_trade_performance.py:431). |
| trader-memory-core | 4-hex ID suffix with no existence check before save; same ticker/type/day collision can overwrite (trader-memory-core/scripts/thesis_store_parts/persistence.py:75-88; trader-memory-core/scripts/thesis_store_parts/lifecycle.py:180). |
| trader-memory-core | CLI postmortem passes no price adapter (trader-memory-core/scripts/thesis_review.py:552) and writes mae/mfe None back, erasing earlier price-backed values (trader-memory-core/scripts/thesis_review.py:113-122). |
| trader-memory-core | MAE/MFE uses closes not high/low, prefers adjClose against an unadjusted entry, no sign flip for short futures, source label hard-coded fmp_eod (trader-memory-core/scripts/thesis_review.py:66-75; trader-memory-core/scripts/fmp_price_adapter.py:95). |
| trader-memory-core | summary counts pnl>=0 as win and includes INVALIDATED (trader-memory-core/scripts/thesis_review.py:252-254, 279), unlike weekly-performance-digest (pnl>0, CLOSED only). |
| weekly-performance-digest | win_rate denominator includes CLOSED trades with no P&L (weekly-performance-digest/scripts/generate_weekly_digest.py:244-245 vs 275-276). |
| weekly-performance-digest | falls back to pnl_pct and mixes it into dollar winner/loser lists while expectancy adds 0.0 (weekly-performance-digest/scripts/generate_weekly_digest.py:243-253, 279). |

Other defects reported by the audit agents in their notes without a single code line (for example the pair screener using ordinary ADF p-values without correction for many pairs, and the position-sizer Kelly mode sizing above the account) are in the skill records and must be reproduced by a failing test before an overlay fixes them.

## 8. Hardest capabilities

- Difficulty 5: market-top-detector, parabolic-short-trade-planner, theme-detector, us-undervalued-growth-screener.
- Difficulty 4: canslim-screener, cot-contrarian-detector, edge-candidate-agent, exposure-coach, institutional-flow-tracker, kanchi-dividend-sop, macro-regime-detector, mt5-robot-tester, pair-trade-screener, portfolio-manager, stanley-druckenmiller-investment, trader-memory-core, us-market-bubble-detector, us-stock-analysis.

Reasons are in each record's `blockers` and `notes`.

## 9. What this does not show

- That any skill works on real Indian data.
- That the US thresholds are right anywhere. Several are self-described as uncalibrated.
- That upstream is free of other defects.
- Runtime performance, memory use or cost of running 81 skills.
