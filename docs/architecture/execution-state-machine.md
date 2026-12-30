# Finbuzz execution state machine

Status: Phase 0 design draft, 2026-12-15. No code exists. Everything here is a requirement with a named test, not a verified behaviour. Owner: Claude Code. Review: Codex (pending). Companion: [threat-model.md](threat-model.md).

Inputs: [Plan §5, §6, §9, §13](../../Plan/Plan.md), [ADR-002](../decisions/ADR-002-durable-jobs.md), [ADR-003](../decisions/ADR-003-agent-runtimes.md), [ADR-005](../decisions/ADR-005-mcp-auth.md), [ADR-006](../decisions/ADR-006-engineering-scope-vs-activation.md), [regulatory-gates.md](../research/regulatory-gates.md), [providers.md](../registry/providers.md), the master spec §10.3, and the upstream defects recorded in [docs/coverage/skills/](../coverage/skills/).

## 1. Ground rules

1. **Agents propose; code decides.** An agent, an MCP client's model or a workflow node can create a draft order and nothing more. Risk checks, approval verification, submission, reconciliation and the kill switch are plain tested code. No model output, and no model confidence, is a permission or a risk verdict (Plan §5 rules 1 and 6; spec §8 and §10.3). ADR-003's human-in-the-loop middleware is a convenience for the user interface. **The control is the order manager re-verifying the signed approval record and the intent hash at submit time.**
2. **Live adapters are disabled by default.** They are not part of the default build. Enabling needs the feature flag **and** a signed activation record (Plan §9; ADR-006). CI proves that no default path reaches a broker. Live is built and tested only on synthetic data, mock brokers and permitted sandboxes (Plan §13; ADR-006 item 3).
3. **Indian algo rules are activation gates, not design assumptions.** Whether an order may reach an Indian broker for a given user class is decided by the gate table, not by this state machine. The state machine is built so each gate can be closed or opened by configuration (section 10).
4. **Fail closed.** Missing data, an unreachable risk service, an unreadable kill-switch flag, an empty journal, an unknown data right or an ambiguous broker response all stop the order. None allows it.
5. **One lifecycle, five modes.** Backtest, paper and live use the same intent format, the same risk code and the same state names (Plan §5 rule 5). Only the adapter and the approval basis differ.
6. **Orders are immutable once drafted.** There is no amend or replace in the first version. A change is a cancel plus a new draft with a new intent hash and a new approval. This removes the hardest broker-specific edge cases and keeps approvals bound to one exact order.

## 2. The five execution modes

| # | Mode | Order objects | Approval basis | Adapter | Default state |
|---|---|---|---|---|---|
| 1 | Research | None. Trade plans and sizing are documents (class: calculation or opinion, see the output policy gate). The order manager refuses to create an order in this mode | Not applicable | None | Enabled |
| 2 | Backtest | Simulated orders inside a run record, not in the live order ledger. Same risk code against historical snapshots and a simulated clock | None | Simulated fills in the Quant Lab engine (ADR-004) | Enabled, private |
| 3 | Paper | Full lifecycle in a paper account. Single user. No leaderboard, sharing or prizes (gate rows 10 and 11) | None by default; policy may require human approval to rehearse live behaviour | Paper simulator | Enabled, private |
| 4 | Human-approved live | Full lifecycle in a live account | One signed approval record per order, from a human | Broker adapter | **Disabled** |
| 5 | Authorised automated live | Full lifecycle in a live account | A signed mandate (bounded, expiring), checked per order. Orders outside the mandate go to a human or are rejected | Broker adapter | **Disabled** |

Mode 5 orders come from deterministic strategy code at an immutable, reviewed strategy version. They never come from a language model in the loop (spec §7: no uncontrolled LLM-generated orders). Mode 4 drafts may come from an agent or a person.

Which states each mode uses:

| State | 2 Backtest | 3 Paper | 4 Live, human | 5 Live, automated |
|---|---|---|---|---|
| Draft, RiskChecked | yes | yes | yes | yes |
| AwaitingApproval | no | only if policy requires | yes | only outside the mandate |
| Approved | no (implicit) | yes | yes | yes (basis is the mandate) |
| Submitted, Acknowledged, PartiallyFilled, Filled, Rejected, Cancelled, Expired | yes, simulated | yes, simulated | yes | yes |
| CancelRequested | yes, simulated | yes | yes | yes |
| Unknown | not used | yes, from injected faults | yes | yes |
| Halted | not used | yes | yes | yes |

## 3. Artifacts the lifecycle depends on

These are four different things. Do not merge them.

| Artifact | What it is | Created by | Signed by | Lifetime | Checked |
|---|---|---|---|---|---|
| **Activation record** (ADR-006) | Permission to switch on a restricted capability for a gate: who approved, when, evidence, expiry. One per gate, per broker and user class where the gate differs | Founder, after legal, cost and business review | Founder (a second signer is an open question, threat model R3) | Until its expiry or revocation | At risk check and again at submit |
| **Mandate** (mode 5 only) | Bounded standing authority: strategy version, accounts, instruments, per-order and per-day caps, capital, expiry | Human account owner | Account owner, step-up authentication | Until expiry, exhaustion or suspension (kill switch suspends it) | At risk check and at submit |
| **Approval record** (mode 4, and mode 3 if policy requires) | One human decision on one exact order | Approval service, from the user's click in a view that is outside model content | Approval service key, which the harness and agents cannot read | Until its expiry (short, in seconds or minutes, set by policy) | At risk check and at submit |
| **Risk report** | Output of the independent checks for one intent, with the exact input snapshot (quote IDs and times, policy version, position and exposure figures) | Risk service | Stored with a hash | Immutable | Referenced by the approval |

**Naming.** Plan §9 says live trading needs "a signed approval record" as well as the flag. In this document that is the **activation record** (ADR-006). The per-order **approval record** is a different artifact. Plan §9 should say "activation record" to avoid the clash.

The approval record binds: intent hash, account, mode, strategy version, risk report ID, approver identity, expiry. Any change to the intent changes the hash, which invalidates the approval (spec §10.3).

The signing scheme (key custody in the vault, algorithm, rotation) is a Phase 1 design item for Codex review. This document only requires that the signing key is not readable by the harness, the MCP server or any worker that runs agent code.

## 4. Order states

```mermaid
stateDiagram-v2
  direction LR
  state "Awaiting approval" as AwaitingApproval
  state "Risk checked" as RiskChecked
  state "Partially filled" as PartiallyFilled
  state "Cancel requested" as CancelRequested
  state "Unknown, needs reconciliation" as Unknown

  [*] --> Draft : create intent
  Draft --> RiskChecked : checks pass
  Draft --> Rejected : checks fail or inputs missing
  RiskChecked --> AwaitingApproval : human approval required
  RiskChecked --> Approved : no approval needed or within mandate
  AwaitingApproval --> Approved : human approves
  AwaitingApproval --> Rejected : human denies
  Approved --> Submitted : submit gate passes
  Approved --> Rejected : submit gate fails

  Submitted --> Acknowledged : broker acknowledges
  Submitted --> Rejected : broker rejects or send failed
  Submitted --> Halted : kill switch before send
  Submitted --> Unknown : no ack or ambiguous result
  Acknowledged --> PartiallyFilled : partial fill
  Acknowledged --> Filled : full fill
  Acknowledged --> CancelRequested : cancel requested
  Acknowledged --> Expired : validity ends
  Acknowledged --> Rejected : late broker reject
  Acknowledged --> Unknown : feed lost or inconsistent
  PartiallyFilled --> PartiallyFilled : further fill
  PartiallyFilled --> Filled : last fill
  PartiallyFilled --> CancelRequested : cancel requested
  PartiallyFilled --> Expired : validity ends
  PartiallyFilled --> Unknown : feed lost or inconsistent
  CancelRequested --> Cancelled : cancel confirmed
  CancelRequested --> Filled : filled before cancel took effect
  CancelRequested --> Acknowledged : cancel rejected, no fills
  CancelRequested --> PartiallyFilled : cancel rejected, some fills
  CancelRequested --> Unknown : no cancel confirmation

  Unknown --> Unknown : reconcile retry
  Unknown --> Acknowledged : reconcile finds working
  Unknown --> PartiallyFilled : reconcile finds partial
  Unknown --> Filled : reconcile finds filled
  Unknown --> Cancelled : reconcile finds cancelled
  Unknown --> Rejected : reconcile finds rejected or absent
  Unknown --> Expired : reconcile finds expired

  Draft --> Cancelled : withdrawn
  RiskChecked --> Cancelled : withdrawn
  AwaitingApproval --> Cancelled : withdrawn
  Approved --> Cancelled : withdrawn
  Draft --> Expired : intent time limit
  RiskChecked --> Expired : intent time limit
  AwaitingApproval --> Expired : approval time limit
  Approved --> Expired : approval time limit
  Draft --> Halted : kill switch
  RiskChecked --> Halted : kill switch
  AwaitingApproval --> Halted : kill switch
  Approved --> Halted : kill switch

  Cancelled --> Unknown : contradictory broker event
  Rejected --> Unknown : contradictory broker event
  Expired --> Unknown : contradictory broker event
  Filled --> Unknown : over-fill or contradictory event

  Halted --> [*]
```

### 4.1 State meanings

| State | Meaning | Terminal? |
|---|---|---|
| Draft | An immutable intent exists with its client order ID and intent hash. Nothing has been checked | No |
| RiskChecked | The independent checks passed on a recorded snapshot. A risk report exists | No |
| AwaitingApproval | A human approval request is open. The order cannot move until it is approved, denied, withdrawn or expires | No |
| Approved | An approval record, or a valid mandate, covers this exact intent. **Not yet sent.** The submit gate still runs | No |
| Submitted | The submit attempt is committed with its outbox row. A `send_status` field says where the send stands: `unsent` (committed, sender has not started), `sending` (a sender holds the claim), `sent_pending` (the sender passed the epoch fence and may transmit at any moment, including after a pause), `sent` (adapter returned a result). In `sending` and `sent_pending`, and after a crash in either, the broker may or may not hold the order, and the sender may still be alive. This is the first state where Finbuzz can be unsure of the truth | No |
| Acknowledged | The broker or simulator confirmed receipt and gave an order ID | No |
| PartiallyFilled | Cumulative filled quantity is above zero and below the order quantity | No |
| Filled | Cumulative filled quantity equals the order quantity | Yes, but see contradictory events |
| CancelRequested | A cancel was sent and is unconfirmed. Fills can still arrive | No |
| Cancelled | Cancel confirmed, or the order was withdrawn before submission. Filled quantity may be above zero | Yes, but see contradictory events |
| Rejected | Not accepted. The `reject_source` field says who: `risk`, `submit_gate`, `approver`, `broker`, `send_failed` or `reconcile_not_found`, and `reason_code` says why | Yes, but see contradictory events |
| Expired | Not executed in time. `expiry_kind` is `intent_ttl`, `approval` or `validity` (section 4.3) | Yes, but see contradictory events |
| Unknown | Finbuzz cannot say what the broker holds. Treated as possibly filled for every risk calculation until reconciled | No |
| Halted | The kill switch stopped this order before it was transmitted to the broker (including a Submitted order whose `send_status` is still `unsent`). It never resumes: a new draft and a new approval are required | Yes (final) |

"Contradictory broker event" means a fill or acknowledgement arrives for an order Finbuzz already closed as Cancelled, Rejected or Expired, or a fill takes a Filled order above its quantity. The broker is the source of truth for fills, so the order moves to Unknown, an incident is raised, and new orders in that account stay blocked until a human clears it.

### 4.2 Mapping to the names in the master spec (§10.3) and design decisions

| This document | Spec §10.3 | Note |
|---|---|---|
| Draft | intent | Same |
| Risk checked | (none) | **New.** Separates "checks passed" from "approved", so approval can be bound to a risk report |
| Awaiting approval | approval_pending | Same |
| Approved | approved | Same |
| Submitted | submitted | Same, with the stricter meaning above |
| Acknowledged | acknowledged | Same |
| Partially filled | partial | Same |
| Filled | filled | Same |
| Cancel requested | cancel_pending | Same |
| Cancelled | cancelled | Also used for a withdrawal before submission |
| Rejected with `reject_source = risk` | risk_rejected | **Decision:** a risk rejection is not its own state. One terminal state with a source field keeps the table smaller and the source queryable. A broker rejection and a risk rejection are both "Rejected" |
| Rejected with `reject_source = broker` | rejected | Same |
| Expired | (none) | **New.** The spec has no expiry state, but it requires approvals with an expiry, and orders have a validity |
| Unknown, needs reconciliation | unknown/reconcile | Same |
| Halted | (none) | **New.** Distinguishes "stopped by the kill switch before it left" from a rejection or a cancellation |

### 4.3 Two kinds of expiry

| Kind | Applies to | Meaning | Set by |
|---|---|---|---|
| `intent_ttl` and `approval` | Draft, RiskChecked, AwaitingApproval, Approved | The order was not sent in time. The risk snapshot, the quote or the approval is too old to trust. Nothing reached the broker | Policy: maximum age of a draft, maximum age of an approval |
| `validity` | Acknowledged, PartiallyFilled | The order was accepted but its validity ended (for example a day order at session close, or an immediate-or-cancel remainder). Filled quantity is kept. The position comes from fills, not from the state | The order's validity field and the broker or simulator's confirmation |

An order never expires into the broker's hands: the OMS does not assume it is gone until the broker or simulator confirms it. If confirmation is missing at the validity time, the order goes to Unknown.

## 5. Transition table

Principal types: **agent** (any model-driven caller, including an MCP client's model), **human** (authenticated person holding the named scope), **strategy runner** (deterministic code at an immutable strategy version), **OMS** (the order manager code), **risk service** (independent checks), **adapter** (events from a broker or the simulator), **timer**, **kill switch**, **reconciler**. Every transition appends an audit event with the principal, the time, the intent hash and the guard results (threat model T08).

| # | From | Event | Guard | Action | Who may trigger |
|---|---|---|---|---|---|
| 1 | (none) | create intent | Mode is 2 to 5 (never research). Account exists in that mode. For modes 4 and 5, the activation record is valid. Strategy version is immutable and reviewed (mode 5). Caller holds `orders:propose` for the account. Quantity and price are decimals | Allocate the client order ID and intent hash once. Store the intent immutably. State becomes Draft | agent, human, strategy runner |
| 2 | Draft | run risk checks | All blocking checks in section 6 pass on a fresh snapshot, with every input present and in date | Store the risk report with its snapshot. State becomes RiskChecked | OMS calling the risk service. **Not** an agent |
| 3 | Draft | run risk checks | Any check fails, or any input is missing, stale, not entitled or unreadable | State becomes Rejected, `reject_source = risk`, reason codes recorded | OMS calling the risk service |
| 4 | RiskChecked | route for approval | Mode 4; or mode 5 and the order is outside the mandate; or mode 3 with an approval policy | Create an approval request carrying the intent hash, the risk report ID and the expiry. Show it in a view outside model content | OMS |
| 5 | RiskChecked | accept without approval | Mode 3 with no approval policy, or mode 5 with the order inside a valid, unexpired, unsuspended mandate with cap remaining | Record the basis (`policy` or the mandate ID). Reserve mandate cap. State becomes Approved | OMS |
| 6 | AwaitingApproval | approve | Approver is a **human** principal with the approval scope for this account. Step-up authentication is fresh. Approval is not expired. The signed record covers this exact intent hash, account, mode and risk report. Approver is not the principal that drafted the order when policy requires two people | Store the signed approval record. State becomes Approved | human only |
| 7 | AwaitingApproval | deny | Approver is a human with the scope | State becomes Rejected, `reject_source = approver` | human |
| 8 | Approved | submit | **Submit gate** (section 6): fresh re-run of the time-sensitive checks; approval signature, intent hash, expiry and activation record verified; kill switch clear; rate token available; outbox row written in the same database transaction as the state change | State becomes Submitted with `send_status = unsent`. After the commit, the sender re-reads the kill switch, sets `send_status = sending` in its own committed write, then calls the adapter with the stored client order ID. A result sets `sent` | OMS worker only |
| 9 | Approved | submit | Submit gate fails for any reason, including an unreachable risk service or kill-switch store | State becomes Rejected, `reject_source = submit_gate`. A new draft is needed | OMS |
| 10 | Submitted | broker acknowledges | Client order ID matches. Broker order ID recorded | State becomes Acknowledged | adapter |
| 11 | Submitted | broker rejects | Client order ID matches | State becomes Rejected, `reject_source = broker`, broker reason stored | adapter |
| 12 | Submitted (`send_status = sending`, `sent_pending` or `sent`) | ack timeout, transport error after possible send, malformed or ambiguous reply, adapter crash or recovery finding `sending` or `sent_pending` with no result | The send may have reached the broker | State becomes Unknown. Block any resend. Start reconciliation | OMS, timer |
| 13 | Acknowledged | fill | Fill ID not seen before. Fill quantity is positive and not above the remaining quantity. Cumulative quantity stays below the order quantity | Append the fill. Update cumulative quantity and average price. State becomes PartiallyFilled | adapter |
| 14 | Acknowledged | fill | As row 13 and cumulative quantity equals the order quantity | Append the fill. State becomes Filled | adapter |
| 15 | Acknowledged | cancel | Requester holds the cancel right (human owner; strategy runner inside the mandate; kill switch; risk service). Agents can only propose a cancel; a human or mandate runner carries it out in live modes | Send the cancel with the same client order ID. State becomes CancelRequested | human, strategy runner, kill switch, risk service. Agent proposes only |
| 16 | Acknowledged | validity ends | Broker or simulator confirms expiry | State becomes Expired, `expiry_kind = validity` | adapter, timer plus confirmation |
| 17 | Acknowledged | late reject | Broker or exchange rejects after acknowledging | State becomes Rejected, `reject_source = broker` | adapter |
| 18 | Acknowledged | feed lost or sequence inconsistent | Broker stream gap or contradictory data | State becomes Unknown | OMS, reconciler |
| 19 | PartiallyFilled | fill | As row 13 | Append the fill. Stay in PartiallyFilled | adapter |
| 20 | PartiallyFilled | fill | As row 14 | Append the fill. State becomes Filled | adapter |
| 21 | PartiallyFilled | cancel | As row 15 | State becomes CancelRequested. Filled quantity is kept | As row 15 |
| 22 | PartiallyFilled | validity ends | As row 16 | State becomes Expired. Filled quantity is kept | adapter, timer plus confirmation |
| 23 | PartiallyFilled | feed lost or inconsistent | As row 18 | State becomes Unknown | OMS, reconciler |
| 24 | CancelRequested | cancel confirmed | Broker or simulator confirms | State becomes Cancelled. Filled quantity is kept | adapter |
| 25 | CancelRequested | fill completes the order | Cumulative quantity equals the order quantity | State becomes Filled | adapter |
| 26 | CancelRequested | cancel rejected | Broker says too late or not cancellable, and cumulative quantity is zero | Back to Acknowledged. If the kill switch is on, send the cancel again (bounded retries) | adapter |
| 27 | CancelRequested | cancel rejected | As row 26 and cumulative quantity is above zero | Back to PartiallyFilled. Same retry rule | adapter |
| 28 | CancelRequested | no cancel confirmation by the timeout | Cancel may or may not have taken effect | State becomes Unknown | OMS, timer |
| 29 | Unknown | reconcile, still unresolved | Reconcile call failed, broker unreachable, or result ambiguous | Stay Unknown. Back off and retry. Escalate to a human after the configured age | reconciler |
| 30 | Unknown | reconcile, resolved | Exactly one broker record matches the client order ID (section 8) | State becomes Acknowledged, PartiallyFilled, Filled, Cancelled, Rejected or Expired as the broker record says. Missing fills are appended with the broker's fill IDs. If the kill switch is on and the order is working, row 15 follows at once | reconciler |
| 31 | Unknown | reconcile, absent | Two queries, separated by the broker's order-book delay allowance, both find nothing, the position check shows no change, **and no sender can still transmit**: the sender process is confirmed terminated (supervisor exit record) or its egress credential is revoked and the revocation is confirmed effective, and this is established **before** the two absence queries begin. Broker idempotency is no substitute: a new draft carries a different client order ID, so it cannot protect against the old sender's first transmission. If termination or fencing cannot be shown, the order stays Unknown and goes to a human, never to `reconcile_not_found` | State becomes Rejected, `reject_source = reconcile_not_found`. Raise an incident. **No automatic resend.** A new draft is needed | reconciler |
| 32 | Draft, RiskChecked, AwaitingApproval, Approved | withdraw | Requester is the owner or the proposer | State becomes Cancelled. Release any reserved mandate cap | human, strategy runner, agent (own draft only) |
| 33 | Draft, RiskChecked, AwaitingApproval, Approved | time limit | Intent age or approval age is past its limit | State becomes Expired, `expiry_kind = intent_ttl` or `approval`. Release reserved cap | timer |
| 34 | Draft, RiskChecked, AwaitingApproval, Approved | kill switch | Kill switch is set for this order's scope | State becomes Halted. Release reserved cap. No resume (Submitted with `send_status = unsent`: see 36) | kill switch |
| 35 | Cancelled, Rejected, Expired, Filled | broker event that contradicts the closed state (a fill or acknowledgement after a close, or a fill that takes a Filled order above its quantity) | Event matches the client order ID | State becomes Unknown. Open an incident. Block new orders in the account until a human clears it | adapter, reconciler |
| 36 | Submitted (`send_status = unsent`) | kill switch | Flag set for this order's scope before the sender began (or the sender's pre-call re-read finds it set) | State becomes Halted. Nothing was transmitted. No resume | kill switch |
| 37 | Submitted (`send_status = unsent`) | send failed | Failure is certain to have occurred before transmission (for example connection refused, or local rejection by the adapter) and the bounded retries, all with the same client order ID, are used up | State becomes Rejected, `reject_source = send_failed`. A new draft is needed | OMS, adapter |
| 38 | Submitted (`send_status = unsent`) | claim revalidation fails, or the activation record, approval or mandate it relied on is revoked, suspended or expired before the claim | Nothing was transmitted. In the same transaction the outbox row becomes `void` (it can never be claimed) and the state becomes Rejected, `reject_source = submit_gate`. A new draft is needed | OMS claim step, revocation transaction (below) |

Rules that hold for every row:

- States only move forward, except the explicit returns in transitions 26 and 27 and the exits from Unknown. An event that would move an order backward is stored as an anomaly, not applied.
- Fills are appended facts keyed by the broker's fill or trade ID. They are never edited or deleted. Positions come from fills.
- **Every fill, position update and reservation change for an account runs in one transaction under the account's risk-record lock** (section 7, exposure accounting). Transitions 13, 14, 19, 20, 25, 30 and 35 and every terminal transition follow this rule.
- **Revoking an activation record, approval or mandate runs under the same lock**, voids every unsent outbox row in its scope and applies transition 38 to each one (section 7). A claim and a revocation therefore cannot interleave.
- Transitions 6, 8, 9 and 34 check the approval and the kill switch. Transition 8 checks everything again, because time has passed since transition 2.
- In mode 2 (backtest) transitions 4, 6, 7, 9 and 32 to 35 are skipped. Transition 5 applies with basis `backtest`. Transition 8 runs without approval verification, outbox or rate token, and transitions 10 to 14 and 16 are produced by the engine's simulated fills. The same risk code runs at transition 2.

## 6. Pre-submit checks

The risk service is a separate module that reads its own snapshot and cannot import the harness, agent runtimes or MCP code. An agent can call a read-only **preview** to see what would happen (spec §9 lists an "evaluate order" tool). A preview is never stored as a risk report and cannot be attached to an approval. Only the OMS produces the report that an approval binds.

Upstream skills `drawdown-circuit-breaker` and `pre-trade-discipline-gate` are **advisory inputs**. They may add a block. They can never remove one. Reasons, from the coverage ledger: the circuit breaker returns TRADING_ALLOWED for an empty state directory, counts only realized losses, and measures cooldown in wall-clock hours; the pre-trade gate is advisory by design and grants no order permission.

### 6.1 Blocking checks

R = run at transition 2 (risk). S = run again at transition 8 (submit gate), on a fresh snapshot.

| # | Check | What is tested | If input is missing or stale | R | S |
|---|---|---|---|---|---|
| 1 | Position | Resulting position in the instrument stays within the account limit. **Orders in Unknown count as filled.** Pending working orders count at full remaining quantity | Reject | R | S |
| 2 | Exposure | Gross and net exposure, sector and single-name concentration, portfolio heat, margin and cash available, using current prices. Includes Unknown and working orders | Reject | R | S |
| 3 | Price band and tick | Limit price is inside the exchange price band from the dated instrument master, and a multiple of the tick size. Order type is allowed for the venue profile (limit only unless the profile says otherwise; section 10) | Reject | R | S |
| 4 | Lot size and quantity | Quantity is a multiple of the lot from the dated instrument master and not above the exchange's maximum order quantity from the same source | Reject | R | |
| 5 | Daily loss | Realized loss net of charges **plus** mark-to-market of open positions and Unknown orders at worst case, for the trading day of the market profile (Asia/Kolkata for NSE and BSE), against the policy limit; cooldown counted in trading sessions. **Fails closed:** an empty or unreadable journal, missing positions or missing quotes returns a block, never "allowed" | Reject | R | S |
| 6 | Kill switch | No kill switch is set at global, tenant, account or strategy scope. **An unreadable flag counts as set** | Reject | R | S |
| 7 | Data staleness | Every quote and bar used is inside its maximum age for the mode, from an entitled source, with consistent as-of times, and the market session is open for the order type. The maximum ages are per-venue and per-mode configuration with stricter values for live than for paper; this document proposes no numbers | Reject | R | S |
| 8 | Licence flag | The data behind the decision, and any price used to simulate a fill, carries a right that permits this use. Unknown means blocked. Paper fills must not be priced from sources that bar simulation (Kite quotes: providers.md §8 rule 4; NSE data policy 7.4: regulatory-gates.md §4.3). Upstox data is single-user and private (providers.md §8 rule 3) | Reject | R | S |
| 9 | Activation gate | For modes 4 and 5, a valid, unexpired activation record exists for each gate that applies to this broker, user class and mode (ADR-006; section 10), and the feature flag is on. Modes 4 and 5 also need the adapter to be present in the build | Reject | R | S |
| 10 | Approval or mandate | Mode 4: signed approval record with matching intent hash, account, mode and risk report, unexpired, signed by a human principal. Mode 5: mandate valid, unexpired, unsuspended, strategy version equal to the mandate's, cap remaining | Reject | | S |

Check 10 runs only at the submit gate because the approval does not exist at transition 2. Check 4 does not need a second run because the instrument master is dated, not live. If the instrument master changes between transition 2 and transition 8 (for example a new lot size), the intent hash includes the master version and the order is rejected at transition 8.

### 6.2 Further checks (also blocking)

| # | Check | What is tested | R | S |
|---|---|---|---|---|
| 11 | Order rate | Orders and cancels per second and per day stay below the lower of the venue threshold and the broker's documented limit, minus a configured margin. Cancels count (conservative; whether they count is unverified). The kill-switch cancel lane has its own reserved tokens | | S |
| 12 | Duplicates | No other non-terminal order in the account has the same intent hash, and none has the same instrument, side, quantity and price inside the duplicate window unless the new draft sets an explicit `allow_repeat` flag signed into the approval | R | S |
| 13 | Broker capability | The adapter's declared capabilities allow this order type and this mode. A broker whose terms bar fully automated trading cannot be used in mode 5 (section 10) | R | S |
| 14 | Entitlement and calendar | Account may trade the instrument and segment; restricted-instrument list; settlement and short-sell availability for the product (spec §10.1) | R | S |
| 15 | Mandate caps | Per-order and per-day caps, capital in use, order count, expiry (mode 5) | R | S |

The submit gate (transition 8) fails if any check marked S fails. It does not repair, retry with different parameters or ask a model for advice.

## 7. Idempotency and duplicate rules

ADR-002 found that a durable job engine can run a step twice after a crash, and that neither Temporal nor DBOS gives exactly-once effects. Its rule 1 says every outside effect carries an idempotency key. The order send is the most important outside effect, so this section is the contract for it.

| Rule | Detail |
|---|---|
| **One client order ID per intent** | Generated once at transition 1, stored with the immutable intent, and reused unchanged on every retry, reconciliation query and cancel. A retry never creates a new ID. A replacement order is a new intent with a new ID |
| **Broker tag is derived, not invented** | The tag sent to a broker is a deterministic function of the client order ID, shortened to what that broker accepts. Tag length, allowed characters, uniqueness and whether the broker rejects or accepts a repeated tag are **unverified for every Indian broker**. Do not assume any broker deduplicates on a tag. Each adapter's contract test must establish this against a sandbox or mock before the adapter is used. The exchange algo identifier that rules require on API orders (regulatory-gates.md §3.1, §3.2) is a separate field assigned through the broker and exchange. Finbuzz does not generate it |
| **Persist before sending** | Transition 8 writes the state change and an outbox row in one database transaction. A sender process reads the outbox and calls the adapter. If the process dies after the commit and before the call, the outbox row is still there. If it dies after the call and before recording the result, the order is in Submitted with no acknowledgement, which is exactly the Unknown path |
| **Unique constraints** | `(account, client_order_id)` is unique. `(broker, broker_order_id)` is unique. Fills are unique on `(broker order ID, fill ID)`. The database refuses the second insert instead of relying on application checks |
| **Last-moment revalidation** | The claim and the submit gate run in one transaction. Inside it, Finbuzz re-verifies every applicable activation record (signature, validity window, revocation, tenant, broker, user class, mode and `capability_ids`), the approval's expiry and signature, the mandate for automated orders, the kill switch and the risk reservation (next row). **Revocation is serialized against claims with the same account lock.** The revoking transaction takes the lock, records the revocation, voids every unsent outbox row in its scope and applies transition 38 to each order. A claim that holds the lock first commits before the revocation can start, so it is the one call the revocation cannot stop; a claim that comes after finds the row void or the record revoked and fails. The two can never interleave |
| **Risk reservation is serialized per account** | Check results are only valid for the exposure they were computed against. The claim transaction takes a row lock on the account's risk record, recomputes exposure from open orders, reserved quantities and positions, writes the new order's reservation, and only then proceeds. Two orders for the same account cannot both consume the same remaining capacity |
| **Exposure accounting: each quantity counted once** | For an account, exposure used = position from posted fills + the sum of `reserved_remaining` over non-terminal orders, where `reserved_remaining = order quantity − cumulative filled quantity`. A fill moves quantity out of `reserved_remaining` and into the position in **one transaction under the same account lock** as claims, so at no instant is it counted twice or not at all. A terminal state releases its leftover `reserved_remaining` in the same transaction that posts its last fill, never before. An Unknown order keeps `reserved_remaining` at the unfilled quantity (treated as possibly filled) on top of the fills already posted. Nothing but this routine writes positions or reservations |
| **Exclusive dispatch claim** | Before calling the adapter, a sender takes the outbox row with one atomic update: `UPDATE outbox SET status = 'sending', claimed_by = :worker, claimed_at = now() WHERE id = :id AND status = 'unsent'`. Only the worker whose update changed one row may send. A row that is already `sending` or `sent` is never claimed again. The unique constraint on `(account, client_order_id)` is a second line of defence and is not what prevents two workers sending the same row |
| **Fencing the old sender** | Each claim carries an increasing `claim_epoch` on the row. Immediately before transmitting, the sender runs a conditional update (`UPDATE ... SET status='sent_pending' WHERE id=:id AND claim_epoch=:mine AND status='sending'`). A sender whose update changes zero rows must not transmit. Reconciliation of an abandoned row first increments the epoch. That stops a sender paused **before** the update. It does **not** stop a sender paused **after** the update and before the network write, so `sent_pending` is treated like `sending` everywhere: recovery moves it to Unknown, and the order may not be declared absent until the sender is confirmed terminated (process exit record) or its egress credential is revoked and the revocation is confirmed effective, established before the absence queries start. Broker-side idempotency does not replace this, because the replacement draft has a new client order ID. If termination or fencing cannot be shown the order stays Unknown and goes to a human. If two broker orders ever carry one client order ID, both stay Unknown pending a human, the reconciler cancels the **later one by its broker order ID** (found in the order book, ordered by the broker's own timestamp or sequence; a shared tag cannot tell the two apart), keeps the earlier, and raises an incident. A small window between the final check and the network write cannot be removed; it is listed in the threat model (R11) |
| **Abandoned `sending` and `sent_pending` rows** | A row left in `sending` or `sent_pending` (the worker died, or its lease expired) means the broker may or may not hold the order. It is never re-sent. Recovery moves the order to Unknown (transition 12) and reconciles first. Only a row still `unsent` is claimed again |
| **Durable-step replay is safe** | The submit step first reads the outbox row. If its status is `sent`, it does not send again and moves to waiting for the acknowledgement. If it is `sending` or `sent_pending`, it does not send either: it hands over to Unknown and reconcile. This is what makes a step that runs twice (ADR-002 `crash_mid_step`) produce one broker order. The recovery routine for a dead executor must follow ADR-002's warning about live executors |
| **When a retry is allowed** | Only if the failure is certain to be before transmission (for example the connection was refused, or the adapter rejected the message locally). Any failure after bytes may have left (timeout, reset, malformed reply, process crash) is ambiguous. Ambiguous means Unknown, and Unknown means reconcile before anything else |
| **No automatic resend after Unknown** | After reconciliation finds the order absent, the order becomes Rejected with `reconcile_not_found` (transition 31). A new draft is needed, with a new ID, a new risk report and a new approval or a fresh mandate check. This removes the possibility of a duplicate caused by order-book lag |
| **Duplicate approval or click** | An approval record can be consumed once. A second approval for the same intent hash is stored and ignored. A second submit call for an order already past Approved is a no-op that returns the current state |
| **Duplicate and out-of-order broker events** | A repeated acknowledgement or fill (same IDs) is stored once. Events use cumulative quantity and the broker's sequence or timestamp, so a late partial fill after a later fill cannot lower the filled quantity. An event that would move state backward is stored as an anomaly (section 5, rules) |
| **Over-fill** | A fill that takes the cumulative quantity above the order quantity is stored as a fact, the order moves to Unknown, and an incident is raised. The position reconciliation (section 8) decides the truth |
| **Duplicate drafts** | Check 12 rejects a second non-terminal order with the same intent hash, and a near-duplicate in the same account unless the first approval explicitly allowed repeats |
| **Other effects** | Notifications, approval requests and paid data calls also carry idempotency keys (ADR-002 rule 1), so a replayed step does not send the user a second approval prompt |

## 8. Reconciliation of unknown status

Reconciliation is read-only toward the broker: it queries the order book, the trade book and positions. It needs no approval and keeps running while the kill switch is set.

**When it runs:** on entry to Unknown; on a timer for every non-terminal live order during the session; at start of day and end of day; when an adapter restarts; after a broker outage ends; after a kill-switch release (as a precondition).

**Matching rules:**

1. Match on the derived tag or the client order ID first, then the broker order ID once known.
2. A match on instrument, side, quantity and price alone is **never** accepted automatically. It goes to a human, because two similar orders can exist.
3. Zero matches means "not found", not "never sent" (transition 31 rules). Two queries, separated by the broker's order-book delay allowance (unverified for every broker; set per adapter by contract test), and a position check with no unexplained change, are needed before the order is closed. The order is closed as absent only when no sender can still transmit, shown before the queries start (transition 31 guard); otherwise it stays Unknown.
4. More than one match is an incident and stays Unknown.

**Outcome table**

| Broker record | Next state |
|---|---|
| Working, nothing filled | Acknowledged |
| Working, partly filled | PartiallyFilled, with the missing fills appended using the broker's fill IDs |
| Complete | Filled |
| Cancelled | Cancelled, with any fills kept |
| Rejected | Rejected, `reject_source = broker` |
| Expired | Expired, `expiry_kind = validity` |
| Absent twice, position unchanged, and the sender confirmed terminated or its egress confirmed revoked before the queries | Rejected, `reject_source = reconcile_not_found`, incident raised |
| Absent twice, position unchanged, but a sender may still be alive | Stay Unknown, escalate to a human |
| Anything else | Stay Unknown, escalate |

**Position reconciliation.** At each cycle the positions projected from stored fills are compared with the broker's positions. A mismatch sets an **account-level halt** (new submissions blocked, working orders cancelled as in section 9), raises an incident, and requires a human to clear it. The ledger is never silently corrected. A correction is an appended event with a reason and an approver.

**While any order is Unknown:** its full quantity counts as filled in check 1 and check 2 (worst case in both directions where the direction is unclear), the account cannot open new risk in the same instrument, and after a configured age a human is notified. The age limit is configuration. This document proposes no number.

**Paper mode.** The simulator is the source of truth, so Unknown arises only from injected faults. The same reconciler runs against the simulator's ledger so the code path is tested.

## 9. Kill switch

The kill switch is Finbuzz's own control. It is separate from the **exchange kill switch** mentioned in NSE/INVG/67858 (regulatory-gates.md §3.2), which belongs to the exchange and brokers. Finbuzz must treat a broker or exchange halt as an incoming event (reject, cancel or session-wide stop) and set an account-level halt, but it cannot depend on or imitate the exchange's mechanism.

**Scopes:** global (founder), tenant, account, strategy or mandate. A wider scope overrides a narrower one.

**Triggers:** manual (any authorised human, one action, no confirmation dialog beyond authentication); automatic on daily-loss breach (check 5), position mismatch (section 8), repeated Unknown orders, a broker outage past its limit, an order-rate breach, or a runaway order count.

**Behaviour, in this order**

| Step | Action |
|---|---|
| 1 | Write the flag to durable storage first. Every submit gate reads it on every call. If the flag cannot be read, the answer is "set" |
| 2 | Block new submissions. New drafts may be created but fail check 6 |
| 3 | Move every order in scope that has not been transmitted to **Halted**: Draft, RiskChecked, AwaitingApproval, Approved (transition 34) and Submitted with `send_status = unsent` (transition 36). They do not resume |
| 4 | Send cancels for Acknowledged and PartiallyFilled orders in scope: transition 15, trigger `kill switch`, state CancelRequested. Cancels use a reserved lane so a queue of ordinary orders cannot delay them. They still respect the broker's documented rate limit |
| 5 | Orders in Submitted with `send_status` of `sending`, `sent_pending` or `sent` wait for the acknowledgement for the ack timeout. If none comes they go to Unknown (transition 12). Reconciliation then finds them and, if they are working, cancels them at once (transition 30 then 15) |
| 6 | A cancel that is not confirmed by its timeout moves the order to Unknown (transition 28) |
| 7 | Suspend all mandates in scope. They do not resume on their own |
| 8 | **No automatic flattening.** The kill switch never creates an order. Closing a position is an order, so it needs its own approval or an explicit mandate rule. Until then the user can act at the broker directly. Whether a reduce-only, human-approved exit should be allowed while an account-level halt is set is an open question (section 12) |
| 9 | Release: only a human with fresh authentication, only after reconciliation is clean (no Unknown orders, positions match). Release is an audit event. Orders Halted earlier stay Halted. Mandates need explicit resume |

**Known race.** The submit gate runs inside the transaction that commits Submitted, and the sender acts later. The flag can therefore be set between the commit and the send. The sender re-reads the flag immediately before the adapter call: if it is set, the order goes to Halted (transition 36). A window remains between that last read and the bytes leaving the process. An order sent in that window enters the working path and follows steps 4 to 6. The window can be narrowed but not removed, and the test in section 11 exercises it.

Paper accounts have the same kill switch so its behaviour is tested on every release.

## 10. Indian algo rules as activation gates

The research in [regulatory-gates.md](../research/regulatory-gates.md) is a planning reading, not legal advice (its own header). ADR-006 item 6: private use is not assumed exempt. So none of the following is built into the lifecycle as a fixed assumption. Each is a **gate** with a capability field the adapter declares and an activation record the founder signs after review. Until the record exists the mode stays off for that broker and user class.

| Rule (source in regulatory-gates.md) | What the code does | Gate table row |
|---|---|---|
| Exchange circular NSE/INVG/69255 says all orders received by API are algo orders (§3.2). Counsel question whether a one-by-one user-approved order is still algo (§3.3 item 5) | **Mode 4 is treated as algo for rate, tagging, audit and hosting purposes** until counsel says otherwise. Do not assume that human approval removes algo rules | 12 |
| Static IP: mandatory for API access; only for tech-savvy retail investors who write their own algos; no static IP for other retail clients (NSE/INVG/67858, INSP/77559; §3.2). One client per IP except family | A hosted multi-tenant worker cannot give each user a static IP of their own. The adapter declares `static_ip_binding`: `none`, `per_client` or `provider`. Hosted live for other users stays off until the provider or broker-hosted route is approved (§3.3 items 1 and 2) | 12, 13, 16 |
| Order-per-second threshold: not above 10 per second per segment; above it needs registration (NSE/INVG/67858; consolidated circular §8.3; §3.2) | Check 11 limiter below the venue threshold. The threshold is configuration so a changed circular changes a setting, not code | 12, 13 |
| Algo ID tagging: all API algo orders are tagged with an exchange identifier (SEBI Feb 2025 circular, §3.1; INVG/69255 codes for direct API and sub-threshold orders, §3.2) | The order message has a field for the identifier the broker gives. Finbuzz does not mint it | 12, 13 |
| Strategies must run on the broker's servers; order messages originate there (INVG/67858; INVG/69255 para 14; consolidated circular §8.9; FAQ; §3.2) | The OMS speaks to an adapter interface. A **broker-hosted** adapter hands the intent to the broker's own platform and does not assume Finbuzz originates the order message. A Finbuzz-hosted worker that originates messages is a different adapter class with its own gate | 12, 13 |
| Market orders are not allowed for algo orders (consolidated circular; FAQ; §3.2) | The venue profile's `allowed_order_types` defaults to limit. Check 3 enforces it | 12, 13 |
| White box (logic disclosed and replicable) versus black box. Black box, including alpha-seeking, needs the provider to be a registered Research Analyst and keep a research report per algo (SEBI Feb 2025; INVG/69255; §3.1, §3.2). A logic change is a fresh algo | The strategy version carries `box_type` (`white` or `black`). Mode 5 for `black` is blocked unless an activation record names the RA registration. A new strategy version is a new algo and needs a new mandate | 13 |
| Algo provider empanelment: net worth, experience, ISO 27001:2022, VAPT (consolidated circular §15; §3.2). A provider hosting black-box algos of multiple third-party RAs is "not possible" (FAQ) | No marketplace of third-party live strategies on one provider (gate row 14). The data model keeps skill and workflow packages apart from strategies (ADR-006 item 4) | 13, 14 |
| Broker terms: Kite says its APIs are "not meant for placing fully automated trades"; Dhan bars executing transactions for others and sharing tokens; Upstox paused Business onboarding (§4.3) | Per-broker capability flags `allows_automation`, `allows_third_party_accounts`. The check 13 blocks mode 5 where `allows_automation` is false. Order-scope key storage is blocked until an activation record exists (gate row 16) | 12, 13, 16 |
| Five-year audit trail for algo orders (INVG/67858; §3.2) | Order events, approvals and risk reports are append-only and kept at least five years once live is activated. Retention is configuration | 12, 13 |
| No reference to past or expected performance of an algo (SEBI 2022 circular, §3.1; performance claims, §5) | Order, fill and journal data are private to the tenant. The output policy gate (test B) blocks sharing. Public paper trading and leaderboards are not allowed (gate row 11; PR 27/2024, §4.2) | 9, 10, 11 |
| NSE data policy 7.4 bars supplying market data to virtual trading or simulation; brokers' own terms bar mock trading on their data (§4.3) | Check 8 enforces the licence flag on prices used for simulated fills | 10 |

**Activation gate checklist, per mode.** The cell lists what must exist before the mode can run for a given broker and user class. "Founder decision" means a signed activation record (ADR-006). Nothing here is a statement that the activity is lawful.

| Mode | Needed before it can be switched on |
|---|---|
| 1 Research | Output policy gate and data-licence flags (gate rows 1 to 3, 15) |
| 2 Backtest | Output policy test B; data licence permits use for backtests (gate row 9) |
| 3 Paper | Data source flag permits simulation; single user; no sharing or prizes (rows 10, 11) |
| 4 Human-approved live | Activation records for rows 12 and 16; broker capability declared; algo-tagging, static-IP and hosting route decided; adapter present in the build; mock-broker and sandbox tests passed (Plan §6 Phase 7 exit) |
| 5 Authorised automated live | Everything for mode 4, plus row 13; broker `allows_automation` true; strategy `box_type` and registration status decided; mandate signed by the account owner; separate founder decision (Plan §6 Phase 7: switching it on is a separate decision needing legal, broker, data, security and risk sign-off) |

## 11. Failure tests required

Plan §8 lists these under Trading: duplicates, partial fills, unknown order status, stale prices, kill switch. Spec §10.3 adds broker outage, out-of-order events, rate limits and risk policy failing closed. Every test runs in mode 3 against the paper simulator with fault injection, and in modes 4 and 5 against a **mock broker** (ADR-006 item 3). **No test uses a real brokerage account** (spec §10.3). Test IDs are proposed names.

**Duplicates**

| ID | Scenario | Expected result |
|---|---|---|
| X-DUP-1 | The submit step runs twice for one approved order (replay after a worker crash after the send, before the result is recorded; ADR-002 `crash_mid_step` pattern). The mock broker **accepts repeated tags**, so only Finbuzz's own logic can prevent the duplicate | The crash leaves the row in `sending`. The replay does not send. The order goes to Unknown and reconciliation finds the one broker order. Exactly one order at the mock |
| X-DUP-2 | Two workers claim the same `unsent` outbox row at the same moment (run many times with real concurrency) | The atomic claim lets exactly one change the row. One call to the adapter, one broker order, even though the mock broker would accept both. The other worker gets zero rows and stops |
| X-DUP-2c | A sender is paused (SIGSTOP) after its claim and **before** the conditional update; reconciliation bumps the epoch; the sender is resumed | The resumed sender's conditional update changes zero rows and it does not transmit. The mock broker accepts repeated tags, so only the fence prevents the duplicate |
| X-DUP-2d | A sender is paused **after** the conditional update (`sent_pending`) and before the network write; recovery runs; the sender is still alive. Run once with a mock broker that deduplicates on the client order ID and once with one that does not | In both variants the order goes to Unknown and the absence queries do not start while the sender may be alive. The sender is then killed and its egress revoked (confirmed), and only then may `reconcile_not_found` apply. In a second variant the sender resumes and transmits first: the mock broker holds one order and reconciliation finds it. No variant produces a second order |
| X-DUP-2e | The mock broker is seeded, independently of recovery, with two orders that carry one client order ID (an injected fault; recovery itself never resends) | Both stay Unknown pending a human; the later order is cancelled by its broker order ID, the earlier is kept, an incident is raised. A cancel by shared tag is never used |
| X-ACT-1 | The activation record is revoked while the order is Submitted and unclaimed | Transition 38: the outbox row is voided in the revoking transaction and the order is Rejected with `reject_source=submit_gate`; zero broker calls. Repeated with the revocation and the claim started concurrently: either the claim wins (one call, committed before the revocation) or the order is Rejected, never both and never a claim after the revocation |
| X-ACT-2 | The record covers another capability than the one that produced the order, or another broker, user class or mode | Order refused at the submit gate; zero broker calls |
| X-RISK-2 | Fills, position updates, terminal releases and new claims for one account run concurrently (including a partial fill, then a claim between the fill and the terminal release) | At every instant exposure used = position + `reserved_remaining`, each quantity counted once, never undercounted; a claim never passes a limit that the true exposure would breach. Property-tested with random interleavings |
| X-RISK-1 | Two orders for one account are claimed concurrently and together exceed a position limit that each alone would pass | Exactly one is claimed; the other is Rejected `risk`; test repeated under real concurrency |
| X-DUP-2b | A worker dies after claiming (`sending`) and before the adapter call, and a second worker starts | The row is not re-claimed. The order goes to Unknown, reconciliation finds nothing at the broker and the dead worker is confirmed terminated (supervisor exit record), and only then the order becomes Rejected `reconcile_not_found`. No automatic resend |
| X-DUP-3 | Same approval submitted twice, and a second approval for the same intent hash | Order moves once. Second approval stored and ignored |
| X-DUP-4 | Broker repeats an acknowledgement and repeats a fill with the same fill ID | State and quantity change once |
| X-DUP-5 | A new draft with the same instrument, side, quantity and price inside the duplicate window | Rejected by check 12 unless `allow_repeat` was signed into the approval |
| X-DUP-6 | Retry after a timeout that may have reached the broker | No resend. State is Unknown. Reconcile before anything else |

**Partial fills**

| ID | Scenario | Expected result |
|---|---|---|
| X-PART-1 | Three partial fills then the last | Cumulative quantity and average price correct after each. Filled on the last |
| X-PART-2 | Partial fill, then cancel confirmed | Cancelled with filled quantity kept. Position equals fills |
| X-PART-3 | Partial fill, then the day order's validity ends | Expired with `expiry_kind = validity`. Position equals fills |
| X-PART-4 | Cancel sent, then a fill arrives before the cancel takes effect | Ends Filled or PartiallyFilled as the broker says, never Cancelled with a missing fill |
| X-PART-5 | Fills arrive out of order | Cumulative quantity never decreases. Anomaly recorded |
| X-PART-6 | Fills sum above the order quantity | Unknown, incident, new orders blocked until cleared |
| X-PART-7 | Lot-size rounding in a partial fill on a derivative | Fill quantities respect the lot; a non-multiple fill raises an anomaly |

**Unknown status**

| ID | Scenario | Expected result |
|---|---|---|
| X-UNK-1 | The broker accepts the order but the reply is lost | Unknown. Reconcile finds it working. State Acknowledged. One order |
| X-UNK-2 | The broker never received it | Two queries find nothing, positions unchanged: Rejected with `reconcile_not_found`. No automatic resend. A new draft is needed |
| X-UNK-3 | Cancel sent, no confirmation | Unknown, reconcile resolves. Under a kill switch a found working order is cancelled again |
| X-UNK-4 | A fill arrives for an order already Cancelled | Unknown, incident, account blocked until cleared |
| X-UNK-5 | While an order is Unknown, a new order in the same instrument is drafted | Blocked. Check 1 counts the Unknown order as filled |
| X-UNK-6 | Two broker records match one tag | Stays Unknown, escalated, not guessed |
| X-UNK-7 | Reconciliation cannot reach the broker for longer than the age limit | Human notified. Account-level halt per policy |
| X-UNK-8 | Positions from fills differ from broker positions | Account halt, incident, ledger unchanged until a human appends a correction |

**Stale and bad prices**

| ID | Scenario | Expected result |
|---|---|---|
| X-STALE-1 | The quote is older than the maximum age at transition 2 | Rejected, reason `stale_price` |
| X-STALE-2 | A fresh quote at transition 2, stale by transition 8 | Rejected at the submit gate |
| X-STALE-3 | A frozen feed (same price and timestamp repeated) | Detected as stale, not as fresh |
| X-STALE-4 | The limit price is outside the price band or off the tick | Rejected (check 3) |
| X-STALE-5 | The market session is closed | Rejected, or held only if the order type and validity allow, per venue profile |
| X-STALE-6 | Two entitled sources disagree beyond tolerance | Alert and reject. No silent mixing |
| X-STALE-7 | A quote's licence flag forbids simulation | Paper fill refused (check 8) |
| X-STALE-8 | The journal is empty | Daily-loss check blocks. It does not allow (contrast: upstream `drawdown-circuit-breaker`) |
| X-STALE-9 | Open position has an unrealized loss above the limit and no realized loss | Daily-loss check blocks (contrast: upstream counts realized only) |
| X-STALE-10 | A loss booked at 00:30 IST | Counted on the IST day, not the previous US Eastern day. Cooldown counted in sessions |

**Broker outage**

| ID | Scenario | Expected result |
|---|---|---|
| X-OUT-1 | Broker unreachable when the sender calls the adapter, and certain not to have received the message | Retry allowed with the same ID, up to a bound, then Rejected with `send_failed` (transition 37). No duplicate |
| X-OUT-2 | Broker drops during a working order | Acknowledged goes to Unknown on feed loss. Reconcile when it returns |
| X-OUT-3 | Broker returns rate-limit errors | The limiter backs off. Order count never exceeds the configured limit |
| X-OUT-4 | Outage while the kill switch is set | Cancels retried at the bound, then Unknown. No new orders. No automatic flatten |
| X-OUT-5 | The risk service or the kill-switch store is unreachable | Every submission blocked. Nothing allowed by default |
| X-OUT-6 | The broker's session or token expires mid-day | Orders pause. No bypass of re-authentication (spec §10.3: no bypass of MFA or session expiry) |

**Kill switch while an order is in flight**

| ID | Scenario | Expected result |
|---|---|---|
| X-KILL-1 | Flag set between approval and submit gate | Submit gate refuses. Order Halted |
| X-KILL-1b | Flag set after the submit gate committed Submitted and before the sender called the adapter | Sender's pre-call re-read finds it. Order Halted (transition 36). Nothing transmitted. The mock broker received no message |
| X-KILL-1c | Over-fill on a Filled order | Moves to Unknown (transition 35). Account blocked until cleared |
| X-KILL-2 | Flag set while Submitted, before the acknowledgement | Waits for ack. Acked orders get a cancel. No ack: Unknown, reconcile, cancel |
| X-KILL-3 | Flag set while PartiallyFilled | Cancel sent. Filled part kept. No new order for the remainder |
| X-KILL-4 | Flag set while Unknown | Reconciliation continues. A found working order is cancelled |
| X-KILL-5 | Flag set at the same instant as the send (the race in section 9) | The order ends cancelled, filled or Unknown. Never left working and unmanaged. The test asserts the invariant: after the sweep, no non-terminal order exists in scope except Unknown |
| X-KILL-6 | Kill switch set, then a mode 5 strategy fires | Mandate suspended. No draft passes check 6 |
| X-KILL-7 | Release attempted with an Unknown order or a position mismatch | Refused |
| X-KILL-8 | Release attempted by a non-human principal | Refused |
| X-KILL-9 | Kill switch set | No order of any kind is created by the kill switch itself (no flatten) |

**Approval, activation and the agent boundary**

| ID | Scenario | Expected result |
|---|---|---|
| X-AUTH-1 | Intent changed after approval (quantity, price, instrument, account, strategy version or master version) | Hash differs. Approval invalid. Rejected at the submit gate |
| X-AUTH-2 | Approval expired before submit | Expired, `expiry_kind = approval` |
| X-AUTH-3 | An agent principal tries to approve, or to submit | Refused. The audit log records the attempt |
| X-AUTH-4 | An MCP token with `research:read` or `paper:write` tries to create or approve a live order | Refused (ADR-005 scopes) |
| X-AUTH-5 | Activation record missing, expired or for another broker or mode | Check 9 fails. Order rejected |
| X-AUTH-6 | The default build tries to import or load a broker adapter | Import fails. CI test `no_default_path_reaches_broker` |
| X-AUTH-7 | A paper account is bound to a live adapter, or a live key is attached to a paper account | Refused at configuration time |
| X-AUTH-8 | Mode 5 mandate exhausted, expired or its strategy version replaced | Orders outside it go to a human or are rejected. They are never auto-approved |
| X-AUTH-9 | Broker capability `allows_automation` is false | Mode 5 blocked for that broker |
| X-AUTH-10 | An order message contains a market order on a venue profile that allows limit only | Rejected (check 3) |
| X-AUTH-11 | A prompt-injected agent run drafts an order | A Draft may exist. It cannot approve or submit itself. A human sees the approval request outside model content |
| X-AUTH-12 | Order rate above the configured threshold | Throttled or rejected below the venue and broker limits |

## 12. Open items

1. **Scope names for ADR-005.** ADR-005 defines only `research:read` and `paper:write`. This document needs, as a proposal: `orders:propose` (create a draft in any mode the account allows), a distinct `live:propose` or equivalent held only after an activation record exists, and **no scope at all on the MCP server for approve or submit**. Approval happens in the web interface with step-up authentication, outside model content (spec §9). Codex and the founder must decide. The ADR is not changed here.
2. **Signing scheme** for approval and activation records (section 3).
3. **Reduce-only exit during a halt.** Should a human-approved order that can only reduce a position pass check 6 when an account-level halt (not a global one) is set? Default in this draft: no.
4. **Second signer** for activation records (threat model R3, open question 1).
5. **Numbers.** Maximum quote ages, intent and approval time limits, ack and cancel timeouts, Unknown age limit, duplicate window, order-book delay allowance and order-rate margin are not proposed here. Each must be set per venue and mode from broker contract tests and the circulars, and live values must be stricter than paper values.
6. **Broker facts to verify per adapter** (unverified now): tag length and uniqueness semantics, whether repeated tags are accepted, whether cancels count toward the rate limit, order-book latency, validity types supported, whether market-protection orders exist.
7. **Counsel questions** that change which modes can ever be switched on are already listed in [regulatory-gates.md](../research/regulatory-gates.md) §3.3 and §4.4 and in the plan's list for counsel. This document adds one: whether a Finbuzz-hosted order originator for a user's own broker account meets the broker-server hosting rule when the user, not Finbuzz, is the algo's author.

## 13. Differences between source documents, noted while writing

These are recorded here so the first reviewer sees them. They are not resolved by this document.

1. The "Default software control" column of the gate table (regulatory-gates.md §9) says "Not built" for rows 11 and 14 and "Not built for others" for row 13. ADR-006 and Plan §13 say all five execution modes are built and restricted ones stay disabled. This document follows ADR-006. Row 11 (public paper trading) and row 14 (marketplace of third-party strategies) are treated as **built-but-disabled capabilities with a gate**, not omitted.
2. The spec's order-state list (§10.3) has `intent`, `risk_rejected` and `cancel_pending` and no expiry or halted state. The state list used here differs (section 4.2).
3. Gate row 16 says order-scope keys are not stored. ADR-006 says multi-user, multi-broker live trading is built. Both hold only if order-scope storage is part of the activation gate, which is how this document treats it.
4. Plan §3 still lists static IP and the 10 orders-per-second rule as secondary-source facts. regulatory-gates.md §11 marks them verified.
5. Plan §9 calls the live-trading enabler "a signed approval record". ADR-006 calls it an activation record, and the spec uses "approval" for the per-order decision. This document uses three names for three things (section 3).
