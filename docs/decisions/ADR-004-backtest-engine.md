# ADR-004: Backtest engine (experiment E4)

Status: accepted for Phase 1 planning; legal reading needs counsel. Date: 2026-12-15. Owner: Claude Code. Review: Codex (pending).

## Decision

Build Finbuzz's own backtest engine for Phase 6. Do not make any third-party engine the hosted product's core. Use permissively licensed engines (zipline-reloaded, bt, LEAN) only as **independent checkers** in tests, never shipped. Keep ManifoldBT and MT5 as bring-your-own adapters. Reconsider NautilusTrader as an optional event-driven adapter if Phase 6 needs its fidelity.

Why own: the core must read one strategy format for backtest, paper and live, take Indian costs, lots, price bands and point-in-time data, and sit behind the licence flags in the data engine. The checkable parts are small (the spike below is 45 lines). The expensive parts (Indian cost schedule, corporate actions, survivorship-free data) are needed with any engine.

## Licences (read from each repository's licence file via GitHub on 2026-12-15)

| Engine | Licence | Effect on a paid hosted service (research reading, counsel to confirm) |
|---|---|---|
| NautilusTrader | LGPL-3.0 | Can be used as a library without opening our code if the library stays replaceable. Large Rust and Python install. Live trading support built in |
| zipline-reloaded | Apache-2.0 | Fine to use. Daily-bar engine; setup is heavy |
| bt | MIT | Fine to use. Portfolio-level allocation tests, daily bars |
| QuantConnect LEAN | Apache-2.0 | Fine to use. C#, very large |
| vectorbt | Apache-2.0 **with Commons Clause** | Commons Clause removes the right to "Sell" the software, defined to include services whose value derives substantially from it. A paid backtest service is at risk |
| PyBroker | Apache-2.0 **with Commons Clause** | Same |
| backtesting.py | AGPL-3.0 | AGPL section 13 can require offering source to users who interact with a modified version over a network. Whether our use (linking, modification, network service) would trigger it was not analysed. Conservative rule: study only, do not use in the product, until counsel says otherwise |
| backtrader | GPL-3.0, last push 2024-08-19 | Copyleft and unmaintained. Study only |
| ManifoldBT | Repository Apache-2.0, but `LICENSE-ENGINE` bars "a product or service whose value derives entirely or substantially from the functionality of the Engine" | Cannot be our hosted backtester without permission. Bring-your-own only |
| OpenAlgo, FinceptTerminal | AGPL-3.0 | Study only; copy nothing |

## Spike: what the own engine must prove

Code and tests: [experiments/e4_backtest/](../../experiments/e4_backtest/) (6 tests, pass). Stdlib only.

| Property | How it is tested |
|---|---|
| A signal from bar t's close fills at bar t+1's open | Explicit fills checked against known prices |
| Equity matches a hand calculation including fees | Five-bar example worked out by hand |
| Matches an independently written calculation | 20 random paths of 80 bars with long and short targets, comparing against a return-sum formula |
| Future data cannot change the past | Altering every bar after bar 30 leaves equity through bar 29 identical |
| The tests can fail | A copy of the engine that fills on the signal bar fails three of the six tests (timing, hand-computed, oracle) |

The "future data" test guards against reading later bars. It does not catch a strategy whose signal itself uses later data, because the signals in the test are fixed. Phase 6 needs a separate check that runs each strategy on truncated history and compares its signals.

## Not covered

Indian costs (the rates are not yet verified; see the blocker in the coverage ledger), lot sizes, price bands, corporate-action adjustment, survivorship, slippage, short-selling rules, intraday bars, and speed. Cross-checking against zipline-reloaded or bt on real bars is a Phase 6 task.

## Consequences

- Phase 6 starts from this engine's interface: bars in, targets in, fills and equity out, no mutation of inputs.
- Each capability record that names an upstream backtest (`backtest-expert`, `manifoldbt-backtester`, `mt5-robot-tester`) keeps its adapter plan from the coverage ledger.
- Counsel is asked whether LGPL use inside a hosted product, and the Commons Clause "Sell" definition, apply as read above.
