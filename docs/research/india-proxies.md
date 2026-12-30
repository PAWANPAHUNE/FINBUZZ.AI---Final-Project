# Proxy and not-applicable register

Addendum R05. The India classification is 42 adaptable + 21 equivalent needed + 13 market neutral + 3 proxy only + 2 not applicable = 81 skills. Integration: 3 as is + 40 adapter + 20 overlay + 18 reimplement = 81 ([india-parity.md](india-parity.md)). The arithmetic is not proof of parity; this register names every proxy and every not-applicable skill and what it cannot do. Every US path is preserved unchanged in the plan. Nothing is runnable in Finbuzz yet: every `runnable` flag is false until Phase 3.

## The three proxies

An Indian proxy is never labelled as the original indicator. Each needs a validated definition before it can leave "India-adapted".

| Skill | Original input | India proxy | Lag and granularity | Fields not available | Calibration limit |
|---|---|---|---|---|---|
| `cot-contrarian-detector` | CFTC Commitments of Traders, released Friday for Tuesday positions, per contract | NSE participant-wise open interest (Client, DII, FII, Pro) in index futures and options | Daily, exchange aggregate, by product class (exact publication time not yet checked) | Per-contract and commercial/non-commercial split; CFTC categories do not map one to one | Own lookback and thresholds must be backtested; rights to redistribute the data are unverified |
| `contrarian-setup-gate` | The COT crowding report | The proxy above, through the same gate | As above | As above | If the proxy is unavailable the gate returns INSUFFICIENT_EVIDENCE, never a guess |
| `news-reaction-failure-analyzer` | US event timestamps, US close, COT crowding | NIFTY or Bank NIFTY index or futures series; RBI, MoSPI, SEBI and NSE event times in IST; the proxy for crowding | Event-to-session mapping at 15:30 IST, special sessions handled | Crowding input is the proxy only | False-positive rates must be re-verified on Indian returns |

Related note: `institutional-flow-tracker` replaces 13F with quarterly shareholding plus FPI and DII flows, labelled a lagged proxy. No 13F or COT equivalence is claimed anywhere.

## The two not-applicable skills

| Skill | Why it does not apply | What is kept |
|---|---|---|
| `kanchi-dividend-us-tax-accounting` | US tax rules (for example holding-period tests) do not describe Indian residents | The US path, unchanged, for US users. India tax is a separate, versioned engine whose rules and rates a tax specialist authors and signs off; it is not built from this skill |
| `mt5-robot-tester` | Targets FX and CFD trading through MetaTrader 5. Finbuzz does not offer it to Indian residents; the regulatory reason is pending counsel confirmation | An isolated, global-only worker with no broker login; refuses a terminal logged into a live account; in-sample-only labelling when forward mode is off |

## FINVIZ

`finviz-screener` is reimplemented for India as a typed filter language over a native Indian universe (INR crore buckets, NSE and BSE, an Indian sector taxonomy). NSE tickers are never sent to FINVIZ. The upstream FINVIZ path stays for US symbols under the US market profile, as a separate path. Blocker: the SEBI cap-category list and a licensed Indian screen dataset are not yet sourced.
