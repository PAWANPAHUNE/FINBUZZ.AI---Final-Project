# ADR-006: Engineering scope is separate from commercial activation

Status: accepted (founder decision, 2026-12-15, answers to the Phase 0 regulatory questions). Owner: founder. Recorded by Claude Code.

## Decision

Finbuzz is engineered to the full original specification. **What can be switched on is a separate decision**, made later by the founder after legal, cost and business review.

1. **No capability is removed or reduced** because it cannot be launched commercially today. This includes live trading for many users and brokers, automated trading, shared and multi-user paper trading, leaderboards, and strategy, agent, skill and workflow marketplaces.
2. **All five execution modes are built**: research, backtesting, paper, human-approved live, and authorised automated live.
3. Restricted capabilities are built and tested with **synthetic data, mock brokers and permitted sandboxes**. Real-money execution, unauthorised multi-user trading, public sharing, regulated strategy distribution, return claims and market-data redistribution stay **technically disabled** behind permission and compliance gates.
4. Skill and workflow marketplaces are **separate** from regulated investment-strategy distribution.
5. Where even private building or testing is restricted, keep the architecture, contracts and requirements and record the exact blocker in the coverage ledger.
6. **Private use is not assumed to be exempt.** The gate table's "private build" column describes what can be tested technically under the data licence. It is not a legal conclusion. Approvals are obtained before enabling anything affected.
7. The exchange-approved algo-provider route, broker partnerships and registrations are kept as future activation options, not dropped.

## What this means in the plan and the software

| Area | Effect |
|---|---|
| Plan §6 Phases 6–8 | Unchanged in scope. Phase 7 builds live infrastructure disabled; Phase 8's marketplace is built as a skill and workflow marketplace, with strategy distribution gated |
| Coverage ledger | Every capability stays listed. Capabilities touched by a regulatory gate carry the gate number from [regulatory-gates.md](../research/regulatory-gates.md) §9 as an **activation gate** |
| States tracked per capability | planned, implemented, tested, verified, restricted (gated), commercially approved. "Commercially approved" is set only by the founder |
| Software controls | An activation record per gate (who approved, when, evidence, expiry) is required before the feature flag has any effect; CI proves that no default path reaches a real broker or shares restricted data |
| Blueprint | The internal Startup & Technical Blueprint shows the full vision, risks, costs, name conflict and upstream defects. Investor and public versions are derived later |

## Open items this creates

- Activation records and gate checks are Phase 1 work (extends the output policy gate).
- Marketplace design must separate "skill and workflow packages" from "strategies with performance claims" at the data model level.
- The founder's later activation decisions need counsel's answers in [lawyer-briefing.md](../../founder-track/lawyer-briefing.md).
