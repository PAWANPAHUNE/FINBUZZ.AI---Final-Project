# ADR-001: How upstream skills get Indian data

Date: 2026-12-14 · Task: FB-001 · Status: accepted for Phase 1 planning; Codex review pending. The audit supports it: of 81 skills, 3 wrap as is, 40 need only a data and output adapter, 20 need a versioned overlay and 18 are reimplemented ([upstream-audit.md](../research/upstream-audit.md) §4)

## Question

Can an unmodified upstream skill produce a correct India result if only its data source is swapped?

## Experiment

`experiments/e1_data_seam/run.sh` runs the upstream VCP screener at commit `314ee8b3`, unchanged. A start-up shim sends its FMP requests to a local gateway serving **synthetic** prices for 12 invented `.NS` symbols. The shim refuses other hosts for the `requests` library only. **The process was not otherwise isolated**: it kept host file and network access (Codex review of 2026-12-15, finding 1). The evidence therefore shows the upstream screener works unchanged against a synthetic gateway; it does not show that upstream code cannot reach other hosts or files.

| Run | Result |
|---|---|
| Gateway has no `SPY` | 0 of 12 evaluated. The report says `not_evaluable` |
| Gateway answers `SPY` with a synthetic Indian index | 12 of 12 evaluated, 11 pass the trend template, scored setups produced |

## What works

- No upstream file had to change.
- With a missing benchmark the screener fails closed instead of guessing.

## What is wrong in the India output

| Defect | Evidence in the generated report |
|---|---|
| Rupee prices printed with a dollar sign | `$1200.57` |
| Indian index reported as `SPY` and `sp500_return_pct` | Report headings and JSON keys |
| US FINVIZ links built from `.NS` symbols | `finviz.com/screener.ashx?...&t=FINX06.NS` |
| Sector is `Unknown` | The quote response carried no sector |

Not tested: Indian holidays against the US session calendar, price bands, corporate actions, real data, or any provider.

The problem is wide. Among the 81 skills, Python files mention `SPY` in 34, `^GSPC` in 29 and `America/New_York` in 40 (text matches, including vendored helpers).

## Decision

1. **US behaviour:** run the upstream script unchanged behind the data gateway. This gives the regression baseline.
2. **India behaviour:** do not relabel upstream output. A Finbuzz wrapper feeds the data engine into the upstream calculation code and renders its own report with the correct currency, benchmark, links and calendar.
3. **Where calculation and reporting cannot be separated:** write a versioned India overlay with a visible diff against upstream.
4. **Never** serve an Indian index under a US symbol in any user-facing result.

Each skill's record in `docs/coverage/capabilities.json` says which of these applies.

## Limits of the mechanism

The shim patches `requests` inside Python. It is a convenience, not a security boundary, and it misses code that uses `urllib` or `yfinance`. Real egress control must be enforced by the sandbox's network policy. **Phase 1 acceptance test (B-5):** upstream scripts run in an enforced sandbox that allows only the synthetic gateway and a temporary output folder, and a planted `urllib`, `subprocess` and file-read probe all fail.
