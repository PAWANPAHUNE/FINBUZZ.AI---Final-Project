# ADR-010: Backtest engine and practice account (part 11)

Status: decided by the architect job for the build of part 11. Date: 2026-12-25. Builds on [ADR-004](ADR-004-backtest-engine.md) (own engine) and [ADR-006](ADR-006-engineering-scope-vs-activation.md) (built but off). Checked against the code of `build-all` at `997c627`.

## Decision

1. **One engine of our own, daily bars, in `src/finbuzz/quant/`.** No new library. It walks the trading days from `ctx.data.trading_days` one by one. Money is counted in `Decimal`, in real shares and real (uncorrected) prices; splits and bonuses change the share count on their ex-day and dividends arrive as cash. Signals are worked out on prices corrected for splits and bonuses.
2. **One strategy file, data and not code.** YAML read into `quant.spec.Strategy`. Rules are short formulas (`close > sma(close, 200) and rsi(close, 14) < 30`) read with Python's `ast` in parse mode and walked against a closed list of names. Nothing is ever given to `eval`. The same `Strategy`, the same `quant.fills.fill` and the same `quant.costs.bill` serve the test and the practice account. A version is its SHA-256 (`spec.digest`).
3. **No future data, in three layers.** (a) The formula list holds only functions that look back: no negative lag, no figure over the whole period, a rank only across the members of that day. (b) Members, figures and actions are asked with `known_on=day`. (c) Before any result is shown the engine works out the signals again with the history cut off at sampled days (`quant.cheats.same_when_cut`) and refuses the result if one signal differs. A rule decided at the close of day t is filled at the open of day t+1 at the earliest.
4. **Fills that can fail.** A share locked at its band is not bought (upper) or sold (lower). No free source gives each share's band, so a lock is read from the bar: high equals low, and the change from the last close is one of the bands of `circuit.share_bands` within one price step. At most 5% of the day's volume is filled (changeable); the rest of a day order lapses and is reported. A gap through a stop fills at the open. Slippage in basis points, charges from the dated rule book through `services.risk.rates.tariff`. Money from a sale can be used from the next trading day (`settlement.equity_days`). Selling shares that are not held is refused in the delivery segment.
5. **Honest scoring.** Every evaluation of any strategy is one row in `quant_tries`. The chance of luck (`finance.stats.deflated_sharpe`, `overfitting`) uses the count of the whole space. The last part of the period is held back; the first look at it is recorded in `quant_holdouts` and every later look is marked "seen before". When `data.panel.check` does not say PASS, the result is `partial` and never called free of survivorship.
6. **Practice account as tables, one market day in one transaction.** Orders carry one key each; fills and cash are added, never changed; `practice_days` marks a settled day. `practice.catch_up` works through every missed market day in order, so a Mac that slept loses nothing and does nothing twice. `risk.switch.orders_allowed(conn)` is asked inside the transaction that saves an order, and a stop cancels all open practice orders at the next day's work.
7. **Virtual orders without a click need a mandate.** A forward test is started by a person who approves one exact thing: this strategy version, this practice account, until this day, at most this much for each order. Inside that mandate the engine may place virtual orders by itself. Everything else (your own practice orders, the conditional ticket N-52) waits for a yes each time.
8. **What stays off:** shared practice accounts and rankings among people (`public_paper_trading`), the strategy market (`strategy_marketplace`), every live path. They are built, tested on made-up accounts with the switch turned on inside the test, and answer "built but switched off" in the app. The readiness review ends in "not switched on" whatever the score.
9. **Trials, kept only if better on later dates:** Log-HAR and GARCH ranges (library `arch`, already installed) against a plain average; classic machine learning (`scikit-learn`) against a simple rule. A large pretrained price model is **not** tried: none fits beside PostgreSQL and the search model in 8 GB, and the ledger already said no to Chronos. The technique `forecasting` is therefore answered by the small models, and the page says so.

## Rejected

| Choice | Why not |
|---|---|
| vectorbt, PyBroker | Commons Clause; fast because it works on whole columns, which is exactly where future data slips in |
| backtesting.py, backtrader | AGPL and GPL; study only (ADR-004) |
| zipline-reloaded, NautilusTrader, LEAN | Heavy installs, US calendars or another language; nothing an 8 GB Mac needs for daily bars. `bt` as a checker would be a new dependency; the reviewer writes a small independent backtester instead |
| Strategy as Python code | Cannot be shown back in plain words, cannot be checked for future data, and a model would write code that runs with our rights |
| A formula language of nested YAML | Unreadable for a person; a model gets it wrong more often than one line of text |
| Only corrected prices for money | A split would change old rupee amounts and the charges on them |
| Each share's real price band | Not free. Reading the lock from the bar is the nearest honest thing; it misses a lock that opened again during the day, and the result says so |
| A yes for every virtual order of a forward test | The test would stand still whenever the person is away, which defeats it |
| Intraday bars | No free Indian source with history; the engine says "daily bars only" and refuses intraday rules |
| Options test on expired contracts (N-29) from NSE files | Only from files the founder saved, and only two years from FYERS when a key exists. Built to read those files; without them it says what is missing |

## Not proven, and what would prove it

- Indian charges: several rule rows are `verified: false`; every result that uses one says so. The rule book starts on 1 October 2024 (price step: 15 April 2025). Older days are counted at the oldest rates that exist, and the result says from which day; the older rows are a gap with an owner in [what is missing](../architecture/what-is-missing.md).
- The rights `derive` (a test) and `paper_trading` (the practice account) of each source are checked from part 11 on; before it nothing checked them. AMFI, FYERS and Angel One have neither today, so fund values cannot be tested or practised with until the founder records the right on the Sources page.
- Real fills: only a real broker shows them. The simulator is strict on purpose.
- Ten market days of a forward test in a row: needs ten market days.
