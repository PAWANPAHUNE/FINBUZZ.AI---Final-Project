# Finbuzz web information architecture

Status: Phase 0 design proposal, 2026-12-15. Nothing here is built. Owner: Claude Code (FB-001). Review: Codex (pending). The web app is Phase 4 work ([Plan §6](../../Plan/Plan.md)); this document fixes the shape early so Phase 1 and 2 contracts do not trap it.

**What is decided and what is proposed.** Decided by the founder ([Plan §2](../../Plan/Plan.md)): a premium adaptive workspace, 12 areas, three density modes, light and dark. Decided by [ADR-006](../decisions/ADR-006-engineering-scope-vs-activation.md): restricted features are built and switched off behind activation gates. Everything else below (screen names, thresholds, URL shapes, API resource names) is a **proposal** for review. Numeric budgets in §8 are targets to calibrate in Phase 4, not measurements.

**Sources read.** [Plan](../../Plan/Plan.md) §§2, 5, 6, 13; [master spec](../../FINBUZZ_MASTER_BUILD_SPEC.md) §§1-3, 5-7, 9; [coverage ledger](../coverage/coverage.md) and [capabilities.json](../coverage/capabilities.json) (123 entries: 81 skills, 14 workflows, 6 skillsets, 4 bundles, 2 agents, 2 commands, 14 maintainer items); [regulatory gates](../research/regulatory-gates.md) §§9-10; [ADR-005](../decisions/ADR-005-mcp-auth.md); [ADR-006](../decisions/ADR-006-engineering-scope-vs-activation.md). The master spec has no section on web accessibility, density or performance; §8 here is new design, not a restatement.

## Contents

1. Design rules
2. The twelve workspaces and where every capability lands
3. Navigation and global elements
4. Three kinds of "you can't": entitlement, policy, activation gate
5. Density modes and light/dark
6. Key user journeys
7. Web and MCP parity
8. Accessibility, performance and mobile acceptance criteria
9. Sitemap
10. Discrepancies, open questions, and next owner

## 1. Design rules

These follow from [Plan §5](../../Plan/Plan.md) core rules 3, 4, 6, 8 and 9 and from spec §3 ("render unavailable integrations explicitly rather than hiding failed capabilities").

1. **The web is a client of the shared API.** It holds no business logic, no licence logic and no gate logic. Every decision (entitlement, output class, activation state, budget) comes from the API as a typed status. The same status reaches MCP clients. A feature that exists only in the web fails CI unless it is a listed exception (§7).
2. **Nothing is hidden because it is unavailable.** A capability that is unlicensed, gated, blocked by policy, or unverified is shown with its state and the exact unblock step. Hiding is allowed only for capabilities with no user screen at all (§2.3).
3. **Never invent a number.** Missing, stale and not-entitled data render as such (Plan rule 4). A figure never appears without its source badge (§3.3).
4. **Agents propose, people approve, code decides.** Approval controls are drawn by the Finbuzz shell from the stored order preview, never from model-generated text, and no screen lets an agent approve itself (Plan rule 6; spec §9).
5. **Honest status on every capability.** Each capability card shows its ledger flags (mapped, runnable, verified, India-adapted, India-verified, live-approved) and says "synthetic data" or "mocked" where that is the evidence. Mocked never counts as verified ([Plan §8](../../Plan/Plan.md)). Today all 123 ledger entries are *mapped* and none is runnable or verified, so a Phase 4 build must not show a green state it has not earned.
6. **Safe by default.** Default mode makes no external calls and uses synthetic fixtures. Default mode of any new automation, ticket or key is read-only or paper.
7. **One object model.** Every saved thing (portfolio, strategy, workflow, automation, report, run) has an owner tenant, a market, a version and a run or artifact ID, so a link opened on the web, in an MCP client or in an exported report resolves to the same object.

## 2. The twelve workspaces and where every capability lands

### 2.1 Reconciling the spec's navigation with the 12 areas

Spec §3 proposes 17 navigation items plus extras; the founder approved 12 areas (Plan §2). The 12 are the primary navigation. The spec's items map as follows. This is a recorded deviation from the spec's wording, not a loss of function.

| Spec item | Lives in |
|---|---|
| AI Workspace | **AI** |
| Markets | **Market** |
| Research, Screeners | **Research** (Screeners is a screen); market-wide theme and sector screens are in **Market** |
| Portfolios | **Portfolio** |
| Trading | **Trading** |
| Quant Lab, Backtesting | **Quant Lab** |
| Automations | **Automation** |
| Agents | **Agent Studio** |
| Workflows | **Workflow Builder** (definitions); **Automation** (scheduled instances) |
| Skills | **Agent Studio** (catalogue); each skill is also launched from the workspace it belongs to |
| Risk Center | **Risk** |
| Journal | **Journal** |
| Integrations | **Integration** |
| Reports | Global artifact library (§3.3), opened from any workspace |
| Settings, billing, team administration | Account menu, not workspaces |
| Approval inbox, data status, execution history | Global approval inbox (§3.3); data status in **Integration**; execution history in **Trading** and in the run tray |

### 2.2 Ledger groups mapped to workspaces

The Phase 4 exit says every capability has an access path ([Plan §6](../../Plan/Plan.md)). This table covers all 123 ledger entries. "Primary" is where the screen lives; chat in **AI** can invoke anything non-internal, but chat is never the only path to a capability that has a screen. Ledger groups are the `category` field of [capabilities.json](../coverage/capabilities.json). Two upstream groups are mixed, so they are split per ID.

| Ledger group (count) | Primary workspace and screen | Split, cross-listing and notes |
|---|---|---|
| `market-regime` skills (17) | **Market**: Regime, Breadth and uptrend, News and catalysts, Sectors | `breakout-breadth-analyzer`, `breadth-chart-analyst`, `market-breadth-analyzer`, `uptrend-analyzer`, `downtrend-duration-analyzer`: Breadth. `ftd-detector`, `ibd-distribution-day-monitor`, `market-top-detector`, `us-market-bubble-detector`, `market-environment-analysis`, `macro-regime-detector`, `cot-contrarian-detector`, `crypto-regime-analyzer`: Regime. `market-news-analyst`, `news-reaction-failure-analyzer`: News. `sector-analyst`: Sectors. **`exposure-coach` goes to Risk** (Exposure and heat) because its output is a posture percentage; the ledger holds it on a regulatory decision about posture outputs (an output-policy matter, not an activation gate). |
| `strategy-research` skills (16) | **Quant Lab** | 14 here: `quant-method-selector`, `backtest-expert`, `edge-candidate-agent`, `edge-hint-extractor`, `edge-pipeline-orchestrator`, `edge-signal-aggregator`, `manifoldbt-backtester`, `mt5-robot-tester`, `residual-edge-analyzer`, `strategy-pivot-designer`, `stockbee-20pct-study`, plus three with no screen of their own (`edge-concept-synthesizer`, `edge-strategy-designer`, `edge-strategy-reviewer`), which run inside the Pipeline screen. `scenario-analyzer` goes to **Research** (Scenarios). `stanley-druckenmiller-investment` goes to **Market** (Macro synthesis). |
| `swing-opportunity` skills (9) | **Research**: Screeners | `vcp-screener`, `canslim-screener`, `finviz-screener`, `relative-strength-ranker`, `stockbee-momentum-burst-screener`, `stockbee-exhaustion-hammer-screener`. `theme-detector`: **Market** (Sectors and themes). `breakout-trade-planner`, `vcp-intraday-entry`: **Trading** (Trade plans). |
| `trade-planning` skills (9) | **Risk**: Sizing, Checks, Exit rules | `position-sizer`, `volatility-target-sizer`, `futures-position-sizer`, `drawdown-circuit-breaker`, `pre-trade-discipline-gate`, `contrarian-setup-gate`, `exit-manager`. Upstream filed `technical-analyst` and `us-stock-analysis` here; they go to **Research** (Charts; Instrument). |
| `meta` skills (9) | Split | `trading-skills-navigator`: **AI** (guided discovery). `earnings-calendar`, `economic-calendar-fetcher`, `fxmacrodata-calendar`: **Market** (Calendars; earnings also shown in Research Events). `data-quality-checker`: **Integration** (Data status) and called by Risk checks. `skill-designer`, `skill-idea-miner`, `dual-axis-skill-reviewer`, `skill-integration-tester`: **Agent Studio** (privileged). |
| `dividend-income` skills (6) | **Research**: Income | `value-dividend-screener`, `dividend-growth-pullback-screener`, `dividend-growth-ranker`, `kanchi-dividend-sop`. `kanchi-dividend-review-monitor`, `kanchi-dividend-us-tax-accounting`: **Portfolio** (Income review; India tax stays blocked until a specialist signs off). |
| `advanced-satellite` skills (7) | Split | `earnings-trade-analyzer`, `pead-screener`, `stockbee-episodic-pivot-analyzer`, `institutional-flow-tracker`: **Research** (Events and flows). `options-strategy-advisor`, `pair-trade-screener`: **Research** (Derivatives and pairs). `parabolic-short-trade-planner`: **Trading** (Trade plans). |
| `trade-memory` skills (6) | **Journal** | `signal-postmortem`, `trade-performance-coach`, `weekly-performance-digest`, `stockbee-setup-fluency-trainer` (Practice), `trade-hypothesis-ideator`. `trader-memory-core` is the store behind Journal and Memory, with no screen of its own. |
| `core-portfolio` skills (2) | **Portfolio** | `portfolio-manager`: Holdings and Reviews. `us-undervalued-growth-screener`: **Research** (Screeners), cross-listed in Portfolio Construction. |
| Workflows (14) | Definition: **Workflow Builder**. Result: the workspace of its domain | `market-regime-daily`: Market. `swing-opportunity-daily`, `stockbee-ep-daily`, `stockbee-20pct-study-daily`, `earnings-weekly`, `multi-asset-opportunity-daily`, `shapiro-contrarian`: Research (multi-asset results also in Market). `core-portfolio-weekly`, `portfolio-holdings-review`, `kanchi-dividend-weekly`: Portfolio. `strategy-research-pipeline`: Quant Lab. `trade-memory-loop`, `monthly-performance-review`, `stockbee-fluency-loop`: Journal. All 14 can be scheduled from **Automation**. |
| Skillsets (6) and bundles (4) | **Agent Studio**: Packages | Skillsets `core-portfolio`, `dividend-income`, `market-regime`, `strategy-research`, `swing-opportunity`, `trade-memory`; bundles `analysis`, `backtesting`, `portfolio`, `screeners`. Each workspace also lists its own skillset's members. |
| Agents (2) and commands (2) | **Agent Studio**: Agents (also the 30 Finbuzz roles of spec §4) | `scenario-analyst`, `strategy-reviewer`; commands `scenario-analyzer` and `us-undervalued-growth-screen` are also slash commands in **AI** and entries in the command palette. |
| Maintainer items (14) | Mostly no user screen (§2.4) | Six feed a screen: `provider-contracts` and `provider-contract-canaries`: **Integration** (Provider health, read-only). `workflow-replay-and-runners`: **Workflow Builder** (Replay). `quality-dashboard` and `autonomous-skill-loop`: **Agent Studio** developer panel, privileged. `weekly-core-collect`: **Portfolio** (a position-and-quote collection job, covered by the import screen). |

Counts check: 17 + 16 + 9 + 9 + 9 + 6 + 7 + 6 + 2 = 81 skills; 81 + 14 + 6 + 4 + 2 + 2 + 14 = 123 entries. The "primary" assignments are a proposal; the ledger itself carries no web home, so Phase 4 adds a `ui_home` field to the registry and a CI check against the ledger (PAR-5).

### 2.3 The twelve workspaces

Order below is Plan §6's build order; navigation grouping is in §3.2. For each: purpose, main screens, primary jobs, and capabilities. "Gates" names the activation gate (regulatory-gates §9 row number, written G4 and so on) or output class (A1-A4, §4) that restricts the workspace. "(planned)" marks workspaces that Plan §6 Phase 4 builds after the first five, as their backends land.

**1. AI**
- Purpose: the conversational front door. It routes a request to one of the five service modes in spec §2 (tool, agent, workflow, automation, delegated objective) and shows how it chose.
- Screens: Conversation with artifact panel; Run inspector (run ID, capability version, inputs, outputs, cost, provenance, status); Agent picker; Prompt library (the same prompts MCP exposes); Thread history.
- Jobs: ask a question and get cited results; invoke a named skill or agent; turn a chat result into a saved object (watchlist, report, portfolio draft, automation draft); see why an answer was blocked.
- Capabilities: the 30 agent roles (Master Orchestrator first), the two upstream agents, the two commands, `trading-skills-navigator`. Every non-internal capability is invokable here.
- Gates: output policy applies to every message (A4 blocked for non-founder users).

**2. Research**
- Purpose: understand one instrument, one screen result, one event.
- Screens: Instrument (price, filings, fundamentals, peers, evidence bundle, thesis); Screeners (rule builder, saved screens, results table); Events and flows (earnings, results reaction, PEAD, episodic pivots, ownership flows); Income (dividend discovery and ranking, Kanchi SOP); Derivatives and pairs (option payoff, Greeks, pair screens); Charts (image upload, technical read); Scenarios.
- Jobs: research a company with citations; screen on the user's own rules; check an earnings reaction; price an option structure on user inputs; save a thesis with an invalidation rule.
- Capabilities: `swing-opportunity` screeners, `dividend-income` screeners and SOP, `advanced-satellite` except the short planner, `technical-analyst`, `us-stock-analysis`, `scenario-analyzer`, `us-undervalued-growth-screener`, workflows `earnings-weekly`, `swing-opportunity-daily`, `shapiro-contrarian`.
- Gates: ratings, targets and "top picks" are A4 (G4, G2). Screen results are labelled "matches your rules" (G2). `us-stock-analysis` and `scenario-analyzer` are blocked in the ledger on exactly this.

**3. Market**
- Purpose: market and macro posture, not single-stock opinion.
- Screens: Regime (market-regime-daily report); Breadth and uptrend; Macro and calendars (economic, FX macro, earnings); News and catalysts; Sectors and themes; Crypto.
- Jobs: run the daily regime workflow for India or US; read breadth and top risk; check this week's releases; track a theme.
- Capabilities: the `market-regime` group except `exposure-coach`, the three calendars, `theme-detector`, `stanley-druckenmiller-investment`, workflows `market-regime-daily` and `multi-asset-opportunity-daily`.
- Gates: sector and index commentary is A3 and allowed; any named security rated inside it is A4. Real-time display depends on the data-licence flag (G1). Ledger blockers: no XNSE calendar adapter, no point-in-time NSE constituents, India crowding and top indicators uncalibrated.

**4. Portfolio**
- Purpose: hold, construct and review portfolios, real or hypothetical.
- Screens: Holdings (broker read-only import or CSV); Construction (objective, constraints, optimiser, target weights and cash); Rebalance preview; Income review; Reviews (drift, thesis review, health); versions and diffs.
- Jobs: import holdings; build a hypothetical portfolio; compare allocation methods; preview a rebalance; schedule a weekly review.
- Capabilities: `portfolio-manager`, `kanchi-dividend-review-monitor`, `kanchi-dividend-us-tax-accounting`, the new optimiser (spec §7 journey 2: equal weight, risk-aware and other validated methods), workflows `core-portfolio-weekly`, `portfolio-holdings-review`, `kanchi-dividend-weekly`.
- Gates: the optimiser may show mechanics and constraints only (G5); named-security weights for others and HOLD/ADD/TRIM/SELL are A4 (G5, G6). Model portfolios are disabled for non-founder users (G6).

**5. Integration**
- Purpose: everything that connects Finbuzz to data, models, brokers and clients, and the proof of what each connection is allowed to do.
- Screens: Providers and licences (rights per provider: store, display, AI use, redistribute); Data status (freshness, coverage, `data-quality-checker` results); Provider health; Brokers; MCP and tokens; Model keys and budgets; Engines (ManifoldBT, MT5 worker).
- Jobs: connect or revoke a provider key; see which figures a licence allows; connect a broker read-only; connect Claude Code or Codex; set a monthly budget.
- Capabilities: `data-quality-checker`, `provider-contracts`, `provider-contract-canaries`, provider adapter registry ([providers.md](../registry/providers.md)).
- Gates: order-capable broker scopes are G16 (and G12); MCP access is G15 (same output policy and licence flags as the web).

**6. Automation** (planned)
- Purpose: durable, user-owned jobs: schedule, event or condition, with limits and approvals. Not a chat thread left running.
- Screens: Templates (spec §6 families: Trading, Portfolio, Market, Quant, Risk, Memory and reporting, Developer); Builder (natural language and form, with preview); My automations (lifecycle state); Run history; Budgets.
- Jobs: create from a template; describe an automation in words and review the generated contract; pause, resume, cancel; see why a run is BLOCKED or WAITING_APPROVAL.
- Capabilities: all 14 workflows as schedulable units, spec §6 templates, the `weekly-core-collect` job, automations that call Risk and Journal tools.
- Gates: live and automated-live modes in the builder are G12/G13 and show locked (§4.3). A natural-language message never authorises live.

**7. Workflow Builder** (planned)
- Purpose: versioned graphs of skills, agents, tools, gates, approvals, subworkflows, transforms, persist and notify steps (spec §5).
- Screens: Library (14 upstream plus the 11 new Finbuzz workflows); Canvas and outline editor; Versions and diffs (India overlays shown as diffs against upstream); Replay with frozen data; Packages used.
- Jobs: run an existing workflow; fork and edit; compare an India overlay to its upstream; replay a past run.
- Capabilities: the 14 workflows, `workflow-replay-and-runners`, `skill-integration-tester` for graph checks.
- Gates: user-authored workflows are declarative and sandboxed; no shell or network permissions. Publishing a workflow to others is part of the package marketplace (§4.3).

**8. Agent Studio** (planned)
- Purpose: see and shape agents and skills: identity, instructions, skills, tools, permissions, memory scope, budget and test status (Plan rule 7).
- Screens: Agents (30 roles plus 2 upstream); Skills catalogue (with ledger flags); Packages (6 skillsets, 4 bundles); Skill designer and reviewer (privileged); Developer health (quality, canary results); Marketplace (gated).
- Jobs: inspect what an agent may call; run an agent's test suite; propose, review and test a skill in a sandbox.
- Capabilities: agents and commands, skillsets and bundles, `skill-designer`, `skill-idea-miner`, `dual-axis-skill-reviewer`, `skill-integration-tester`, `quality-dashboard`, `autonomous-skill-loop`.
- Gates: developer functions need the privileged role. `skill-idea-miner` is blocked until a consent and redaction policy exists. The marketplace is split in §4.3.

**9. Quant Lab** (planned)
- Purpose: hypothesis to validated strategy, with the reasons a strategy was rejected kept.
- Screens: Pipeline (candidate, hints, concepts, drafts, review, revision); Strategies (one typed format for backtest, paper and live); Backtests (setup, data version, in-sample, validation, held-out, costs, results); Robustness (walk-forward, sensitivity, overfitting); Experiments.
- Jobs: design a strategy; run a backtest on a fixed data version; compare runs; promote an approved version to paper.
- Capabilities: the `strategy-research` group (except `scenario-analyzer` and `stanley-druckenmiller-investment`), workflow `strategy-research-pipeline`, engines connected in Integration.
- Gates: backtests are private, labelled hypothetical, and cannot be shared or exported to public pages (G9, Test B). No auto-promotion to live (spec §7 journey 3).

**10. Trading** (planned)
- Purpose: turn an approved strategy into reviewed order previews, paper fills and, when activated, live orders. Five modes: research, backtest, paper, human-approved live, authorised automated live (Plan §2).
- Screens: Trade plans (from `breakout-trade-planner`, `vcp-intraday-entry`, `parabolic-short-trade-planner`; levels user-entered only, G7); Paper accounts; Order tickets and previews; Orders and fills; Reconciliation; **Live modes (restricted)**; **Shared paper accounts (restricted)**; **Leaderboards (restricted)**.
- Jobs: preview and place a paper order; follow an order through its states; reconcile fills; see which mode an account is in.
- Capabilities: the three trade-plan skills; sizing hand-off from Risk; the execution state machine (`docs/architecture/execution-state-machine.md`, planned, not yet written).
- Gates: restricted by activation gate. See §4.3 for exactly what the UI shows.

**11. Risk** (planned)
- Purpose: independent checks that sit between any strategy and any order, plus the kill switch.
- Screens: Policies (limits per account and per strategy); Sizing (position, futures, volatility target); Checks (pre-trade discipline, contrarian gate, drawdown circuit breaker, stale-data and liquidity checks); Exposure and heat; Exit rules; Kill switch.
- Jobs: size a position; set daily and drawdown limits; see why an order failed a check; stop everything.
- Capabilities: the 7 `trade-planning` risk skills, `exposure-coach` (posture, gated), `data-quality-checker`.
- Gates: generated stop and target levels for named securities are A4 (G7); sizing from user-entered levels is A2 and allowed. `exposure-coach` produces a posture percentage whose policy class is `security_opinion`, so for non-founder users it is `blocked_policy` (A4); its India inputs are `blocked_unverified` (ledger blockers). It is not an activation gate.

**12. Journal** (planned)
- Purpose: thesis, trade lifecycle and learning loop.
- Screens: Trades and theses (with invalidation rules); Postmortems; Performance digests (weekly, monthly); Practice (setup fluency); Memory (facts and preferences with scope and retention controls).
- Jobs: record or reconcile a trade; write a postmortem; read the weekly digest; export or delete memory.
- Capabilities: the `trade-memory` group, workflows `trade-memory-loop`, `monthly-performance-review`, `stockbee-fluency-loop`.
- Gates: journal and psychology notes are sensitive personal data; `trade-performance-coach` is blocked until a consent and retention policy is approved (ledger blocker). Journal content is never an input to a shared or public surface.

### 2.4 Entries with no user screen

| Entries | Reason | What surfaces anyway |
|---|---|---|
| 8 `internal`-surface skills: `edge-concept-synthesizer`, `edge-strategy-designer`, `edge-strategy-reviewer`, `trader-memory-core`, `skill-designer`, `skill-idea-miner`, `dual-axis-skill-reviewer`, `skill-integration-tester` | The ledger marks them internal: they run as steps in a pipeline or as a store, not as user-invoked tools. The four skill-development ones have no standalone tool and are reached through the privileged Agent Studio screen | Their results appear in the Quant Lab Pipeline, Journal, or Agent Studio. Their access path is the parent screen, and the access-path test (PAR-5) accepts a parent |
| Maintainer items `ci-pipeline`, `release-pipeline`, `repo-hygiene`, `static-quality-checks`, `shared-code-generators`, `docs-generation`, `dev-utilities`, `maintainer-tests` | Upstream repository maintenance; not product functions | None. They become Finbuzz CI jobs and stay tracked in the coverage ledger, not in the UI |

## 3. Navigation and global elements

### 3.1 Shell layout

```text
+--------------------------------------------------------------------------------+
| top bar: [Finbuzz] [Market: India v] [Account/mode: PAPER v] [Data: Synthetic v]|
|          [Command palette  Ctrl/Cmd+K]   [Cost meter] [Approvals 2] [Runs 1] [Me]|
+--------------+-----------------------------------------------+-----------------+
| left rail    | workspace header: title, tabs for its screens | context panel   |
| 12 areas in  |  gate banner (if any restricted mode here)    | (collapsible)   |
| 4 groups     |  main canvas: tables, charts, forms, chat     | provenance,     |
|              |                                               | run inspector,  |
|              |                                               | policy result   |
+--------------+-----------------------------------------------+-----------------+
```

On narrow screens the left rail becomes a bottom bar and the context panel becomes a sheet (§8.3).

### 3.2 Navigation model

- **Left rail, 12 areas in four groups** that follow the spec's research-to-postmortem loop: *Understand* (AI, Research, Market); *Plan and test* (Portfolio, Quant Lab, Risk); *Operate* (Trading, Automation, Journal); *Build and connect* (Workflow Builder, Agent Studio, Integration). Group names are labels, not extra levels. Plan §6 lists the same 12 in build order; navigation order is by user task. Each item shows a state dot only when something needs the user (an approval waiting, a job failed, a gate banner active).
- **Second level:** the workspace's screens as tabs (§2.3). Maximum two levels in the rail and tabs; deeper structure is inside a screen (a list, then an object, then its versions).
- **Stable deep links:** `/{workspace}/{screen}/{object-id}?market=IN&version=3`. Filters, sort and selected row live in the URL so a link reproduces the view. The same object ID appears in API responses and MCP tool results, and MCP results include the web URL, so a user can move from Claude Code to the web and back (spec §7 journey 5).
- **Not-yet-built workspaces** (those marked planned in §2.3) appear in the rail with their capability list and the state "not built yet", not as dead links. This follows the rule that nothing is silently hidden.
- **Context carries between workspaces.** Opening an instrument from a screener result, a portfolio row or an AI answer opens the same Instrument screen. "Send to" actions (screen result to watchlist, strategy to paper, chat result to automation draft) pass an object reference, not a copy, and keep provenance.
- **Keyboard shortcuts.** Single-character shortcuts are off by default or remappable (WCAG 2.1.4). The command palette is the universal path.
- **Reports and artifacts** are a global library, reachable from the top bar and from every workspace's "Saved" tab. Settings, billing and team administration live in the account menu.

### 3.3 Global elements

| Element | Behaviour | Data and rules |
|---|---|---|
| **Command palette** (Ctrl/Cmd+K) | One input to: go to a workspace or screen; open an object by name or ID; run a skill, workflow or command (`/scenario-analyzer`); ask the AI (prefix `?`); switch market, density or theme; open a gate drawer. Results show workspace and a state chip (locked, blocked, not entitled, synthetic). Actions with side effects open the normal confirmation screen; the palette never executes them directly. | Results come from the capability registry filtered by the user's entitlements and gates, so a locked item appears with its reason rather than vanishing. Announced as a combobox with listbox results; fully keyboard operable. |
| **Market and account switcher** | Two chips in the top bar. *Market*: India (default), US, Global; later markets are plug-ins from a market profile (Plan rule 2). *Account and mode*: tenant workspace, paper account, read-only broker connection, live account (locked unless activated). A mode badge reads **SIM**, **PAPER** or **LIVE**; it is text plus an icon and a distinct border, never colour alone. | Switching market changes calendar and session clock, currency, default number format, universe and available data. It does not change any saved object, which keeps its own market. An unsaved draft that depends on the market asks before the switch. LIVE is never a default and needs an activation record (§4.3). Until licensed data is connected, a **Data: Synthetic** chip is shown and cannot be dismissed. |
| **Source and licence badge on every figure** | Every price, ratio, count or chart point carries a badge: source name, as-of time (event time) and retrieval time, delay class (real time, delayed by licence, lagged by policy, end of day, synthetic, user-supplied), rights flags that matter to this figure (display, store, use with AI, redistribute), entitlement ID, and the capability's verification state. In tables it is a compact icon plus text label opening a popover with the details; the popover is keyboard-reachable and its content is in the accessible name. | Plan rule 3 and regulatory-gates §9 row 1: "show source and time on every figure; block any feed lacking a display licence flag". **Badge scope rule:** one badge covers the smallest unit that shares identical provenance (a whole table column or a whole chart series), and a cell or point that differs (stale, synthetic, different source) gets its own. Copy, export and screenshot flows keep the badge text. A figure whose flag forbids display renders as the typed not-entitled state (§4.1), never as a number. |
| **Output policy chip** | Each AI answer, report section and workflow output carries a chip with its class: A1 Data, A2 Calculation, A3 Commentary, A4 Opinion ([regulatory-gates §10](../research/regulatory-gates.md)). A4 is blocked for any user other than the founder; the block card names the class, the reason and the rule version. | The class is returned by the API's policy check, not guessed in the browser. 29 of the 81 skills have `security_opinion` as their highest class, so this chip appears often in Research, Portfolio and Trading. |
| **Approval inbox** | Bell with a count. Lists items waiting for a human: order previews, automation starts, rebalance proposals, skill promotions, and (for the founder) activation requests. Items are immutable snapshots; "modify" creates a new item. Items expire. | Rendered by the shell from stored previews, outside model-written text (Plan rule 6; spec §9). No agent or automation can approve its own proposal; approval is a human act in the shell. Second-person approval is an optional team policy, so a single-user account (the founder's own) can still approve. A parallel filtered view lives in Automation and Trading. MCP clients can list approvals but not approve live ones (§7.2). |
| **Cost meter** | Chip with month-to-date spend against the tenant budget, with a popover split into model tokens, provider calls and compute. At 80% a warning; at 100% calls are refused with the typed state `blocked_budget`, not silently degraded. | Plan §9: paid providers off by default, hard monthly cap, calls refused at the cap. The founder's own ceiling is ₹5,000 a month; tenant budgets are set in Integration. Per-run cost appears in the run inspector (spec §9). |
| **Run tray** | Bottom-right list of running and recent jobs from any workspace, each with a run ID, state, progress and a cancel control. Opens the run inspector. | Long tasks return a job ID (spec §9). A job survives a closed tab (Plan Phase 5); the tray rebuilds from the API on load. |
| **Gate banner and gate drawer** | Visible, persistent notice wherever a restricted feature is present; the drawer explains the gate. Full behaviour in §4.3. | The activation state comes from the API per tenant and per gate. |
| **Notification centre** | Job finished or failed, data went stale, a limit was hit, an activation record is about to expire. | Quiet by default. Never carries trade calls. |

## 4. Three kinds of "you can't": entitlement, policy, activation gate

Users meet three different restrictions. They have different owners, causes and remedies, so the UI keeps them visually and verbally distinct. All three arrive from the API as typed statuses and are returned identically to MCP clients (§7).

### 4.1 Typed states every screen must handle

Plan rule 4 says results are typed as missing, stale or not entitled and never invented. Proposed status vocabulary (the contract is in [data-contracts.md](data-contracts.md) §1; the web app uses the same values):

| Status | Meaning | What the UI shows | What the user can do |
|---|---|---|---|
| `ok` | Data or result is fresh and entitled | Value with its source badge | Use it |
| `missing` | No data exists for the request (no filing, no bar, instrument not covered) | "No data" naming what was requested and which source was asked | Widen the range, pick another source |
| `stale` | Data exists but is older than the market profile's freshness limit for that data type | Value kept but dimmed with a **Stale** label and as-of time; blocks anything needing a fresh price, such as approving an order | Refresh (if entitled), or continue knowing it is old |
| `not_entitled` | The tenant has no licence, plan or right for this use (display, storage, use with AI, simulation, redistribution) | No number. Names the missing right and the provider | Connect a key, change plan, choose another source |
| `provenance_kind` = `synthetic` or `fixture` (not statuses, so each can combine with `stale` or `partial`) | `synthetic`: generated data. `fixture`: recorded or hand-built test data | Persistent **Synthetic** or **Fixture** stamp respectively on the figure and on every export of it. Tests cover each stamp together with `stale` and with `partial` | Connect licensed data |
| `partial` | A workflow finished with some nodes skipped or blocked | Result plus a list of skipped nodes, each with its reason | Fix the cause and rerun the node |
| `provider_error` | Provider failed or its response no longer matches its contract | Error, last good value if any, retry | Retry, switch provider |
| `blocked_unverified` | A capability or India method is held by a ledger blocker (no entitled data, uncalibrated method, unreviewed rule); [coverage.md](../coverage/coverage.md) lists 81 such blockers | The ledger reason, owner and unblock step; never a value. The capability chip stays at "mapped", not "verified" (Plan §6: "blocked: not verified") | Follow the unblock step; use the US path where one exists |
| `blocked_policy` | The output policy gate stopped this response (class A4, or a performance claim, Test B) | Block card (§4.4) | Use an allowed alternative |
| `blocked_gate` | The feature is built but switched off by an activation gate | Lock and gate chip, gate drawer (§4.3) | Ask the founder to activate; use the simulated path |
| `blocked_risk` | An independent risk check failed | Each failed check with its limit and the value | Change the order or the limit through the proper approval |
| `blocked_budget` | Cost cap reached | Cost meter state and the capped call | Raise the cap in Integration |

### 4.2 Telling them apart

| | Entitlement (`not_entitled`) | Output policy (`blocked_policy`) | Activation gate (`blocked_gate`) |
|---|---|---|---|
| Question it answers | May this tenant use this data this way? | May this sentence be shown to this user? | Is this feature switched on at all? |
| Decided by | Provider licence, plan, rights flag | Output policy gate rules (configuration) | Founder, by activation record |
| Scope | Per provider and per right | Per response | Per feature and per tenant |
| Typical wording | "Your plan has no display right for this feed" | "This is a security-specific opinion (A4). Not available for your account" | "Live orders are built but not activated (G12)" |
| Remedy | Commercial: connect or buy | Rephrase to an allowed request | Legal, cost and business review, then the founder activates |
| Visual | Dashed outline, key icon | Shield icon, class chip | Padlock icon, gate chip |

Icon and wording are different on purpose, and each has a text label, so none depends on colour. A fourth, capability-level state, `blocked_unverified` (§4.1), is not a user restriction at all: it says the capability itself has not earned "verified" yet. It uses a "not verified" label and the ledger's unblock step, and is never shown with a padlock, which is reserved for activation gates.

### 4.3 Restricted by activation gate

[ADR-006](../decisions/ADR-006-engineering-scope-vs-activation.md) says restricted features are built and tested on synthetic data, mock brokers and permitted sandboxes, and stay technically disabled until the founder authorises them. No capability is removed. The workspaces and surfaces affected, and what the user sees **until** an activation record exists:

| Surface | Workspace and screen | Gate (regulatory-gates §9) | Built and tested against | What the UI shows until activated | What still works |
|---|---|---|---|---|---|
| Human-approved live orders | **Trading**: Live modes; approval inbox | G12; order-scope keys G16 | Mock broker, broker sandboxes | Mode list shows "Live (human-approved)" locked with a gate chip. The ticket renders in full with a **SIM** watermark; its only submit is "Send to mock broker". No field accepts order-scope credentials | Research, backtest, private paper |
| Automated live orders | **Trading** and **Automation** builder | G13 | Mock broker | Builder's mode selector shows "Live (automated)" disabled with "Needs G13". Templates that require live are listed with the gate. The kill switch screen works and is exercised against the mock broker | Paper automations |
| Shared or multi-user paper trading | **Trading**: Paper accounts, Sharing | G11 | Synthetic tenants | Sharing and invite controls disabled with the gate chip. A single-user private paper account (G10) stays enabled where the data source's flag permits simulation | Single-user private paper |
| Leaderboards | **Trading**: Leaderboards | §10 rule 1 (no prizes, leagues or rankings on trading results) and G11 | Synthetic participants, in a test tenant only | A gate card only. The screen makes no ranking request; the API answers `blocked_gate`. In a test tenant it shows synthetic participants under a **Synthetic data** banner | Nothing; no real ranking exists |
| Strategy marketplace | **Agent Studio**: Marketplace, Strategies | G14 | Synthetic listings | Gate card; Publish and Subscribe disabled | The package marketplace (next row) |
| Skill and workflow marketplace | **Agent Studio**: Marketplace, Packages | Public sharing is off by default (ADR-006 item 3); kept separate from strategy distribution (ADR-006 item 4) | First-party packages | Browse and install first-party packages; "Publish for others" shows "Public sharing not activated". A package may not carry a strategy or a performance claim | Private packages in own tenant |
| Order-capable broker keys | **Integration**: Brokers | G16 | Mock broker | Scope picker offers read-only; the order scope is listed and disabled with the gate chip; the vault rejects an order-scope key | Read-only holdings and positions |

So the answer to "which workspaces are restricted?" is: **Trading** (live modes, shared paper, leaderboards), **Agent Studio** (the strategy marketplace and third-party publishing), and two parts of other workspaces (the live option in the **Automation** builder and order scopes in **Integration**). The other eight workspaces have no activation gate; they are limited only by data entitlement and by output policy.

**Gate banner.** Trading shows a banner at the top of the workspace for as long as any gate there is inactive: "Live trading, shared paper accounts and leaderboards are built but not activated. This account is in PAPER mode on synthetic data." It cannot be dismissed; it may collapse to a chip for the session, and returns next session and whenever Live modes or Leaderboards open. The banner is not sticky over focus targets (WCAG 2.4.11, §8.1).

**Gate drawer** (opened from any gate chip, the command palette or the banner):

1. Gate number and name, and the list of features it covers.
2. Why, in plain words with a link to the evidence row in regulatory-gates §9. Fixed line: "Research reading for planning, not a legal conclusion." (ADR-006 item 6.)
3. State: Not activated, Pending, Active, Expired or Revoked. When Active or Expired: who approved, when, evidence link and expiry (the activation record).
4. What was built and the test evidence it ran on (mock broker, sandbox, synthetic tenant), so a locked screen is not mistaken for an unfinished one.
5. What the user can do instead (the simulated path or the allowed alternative).
6. "Request activation": creates a task for the founder. Only the founder role, with step-up authentication, can create an activation record. The web has no client-side switch, and a feature flag without a record has no effect (ADR-006). When a gate is Active, the mode badge, ticket and confirmation use LIVE styling and wording that cannot be mistaken for PAPER.

**Related restrictions that are not workspace gates:** non-founder users never see model portfolios, ratings, price targets or generated stop and target levels (G4, G6, G7); these arrive as policy blocks (§4.4), not locked workspaces. Real-time display for others depends on the data-licence flag (G1).

### 4.4 Output policy cards

- **A4 block card.** Shield icon, "Not shown: security-specific opinion (class A4)", the sentence that triggered it is not repeated, rule version, and a short list of allowed alternatives: "Show a screen that matches rules you write", "Calculate position size from levels you enter", "Show the filing and cited facts". The block is logged with class, reason and rule version (regulatory-gates §10 rule 3).
- **Founder private view.** For the founder, A4 content may show but carries a permanent "Private, not for sharing" label, and Share, Export-public and Copy-to-marketing controls are absent on that surface.
- **Test B: performance claims.** Backtest and paper results show a "Hypothetical, private" banner. Return, win rate or risk-return figures cannot be exported to a public page, and for non-founder users any such statement in an AI answer about a security, strategy or Finbuzz itself is blocked.
- **AI disclosure.** Research surfaces carry the AI-use disclosure text slot (regulatory-gates §10 rule 4), empty until a registered route exists.

## 5. Density modes and light/dark

The founder decided on three density modes and light and dark themes (Plan §2). The names, sizes and defaults below are proposals.

### 5.1 Three density modes

Density changes **layout and spacing only**. It never changes which data, badges, disclosures, gate banners or policy chips are present.

| | Comfortable | Standard | Dense |
|---|---|---|---|
| Intended for | New users, AI and Journal reading, touch screens, small screens | Default on desktop | Market, Trading, Quant Lab and Risk tables for experienced users |
| Base text | 16 px | 14 px | 13 px (never below; tables never below 12 px for secondary text) |
| Table row height | 48 px | 36 px | 28 px |
| Control height and target | 44 px | 36 px | 28 px (still at least 24 by 24 CSS px, WCAG 2.5.8) |
| Spacing step | 16 px | 12 px | 8 px |
| Layout | One column or two panes, large figure cards | Two or three panes, context panel open on demand | Multi-pane, context panel docked, more columns visible by default, inline sparklines |
| Source badge | Icon, label and as-of text inline | Icon and label inline, as-of in popover | Column-level badge in the header (badge scope rule, §3.3); a cell gets its own badge only when it differs |
| Numbers | Proportional figures | Tabular figures | Tabular figures, right-aligned, units in header |

Rules:

1. **Default** is Comfortable on mobile and for a new account, Standard on desktop otherwise. The user's choice is stored per account, with an optional override per workspace (for example Dense in Market, Comfortable in Journal). The command palette and the account menu both change it.
2. **Compact must still pass accessibility.** Dense keeps targets at least 24 by 24 CSS px (WCAG 2.5.8), keeps the 2 px focus ring and the 3:1 contrast on UI parts, and keeps spacing so that text spacing overrides (WCAG 1.4.12) do not clip content. If a control cannot meet 24 px in Dense, it gets the 24 px target by padding, not by dropping Dense.
3. **Zoom wins.** At 200% browser zoom and at 320 CSS px width, the layout reflows (WCAG 1.4.10) whatever density is chosen; mobile forces Comfortable.
4. **Safety elements never shrink to nothing.** Mode badge (SIM, PAPER, LIVE), gate banner, policy chip and the Stale and Synthetic stamps have the same visible form in all three densities.
5. **Dense never hides the reason.** A truncated column header or cell has a keyboard-reachable full text.

### 5.2 Light and dark

1. Both themes are first-class, built from the same **semantic tokens** (surface, text, border, accent, positive, negative, warning, info, mode-sim, mode-paper, mode-live). No component uses a raw colour.
2. Default follows the operating system (`prefers-color-scheme`); the user's choice is stored and applies on every device after sign-in. Switching is instant and never reloads a running job view.
3. **Contrast in every theme and every density:** text 4.5:1 (large text 3:1), UI components and chart marks 3:1 (WCAG 1.4.3, 1.4.11). The test matrix is 2 themes × 3 densities × the colour-vision-safe palette option.
4. **Colour never carries meaning alone** (WCAG 1.4.1): gain and loss use a sign or arrow glyph and text as well as colour; Stale, Synthetic, Not entitled, Blocked and Gated each use a distinct icon and word; SIM, PAPER and LIVE use a word, an icon and a border style. Positive and negative colours follow local convention by default and have a colour-vision-safe alternative in settings.
5. Chart palettes are chosen once for both themes, with lines also distinguished by marker shape or dash pattern.
6. Honour `prefers-reduced-motion` (no animated number ticking or chart transitions), `prefers-contrast` and `forced-colors` (Windows high contrast; focus and borders must survive system colours).
7. Reports and PDF exports use the light theme and carry their source badges and Synthetic or Hypothetical stamps as printed text.
8. **Market formatting is separate from theme and density:** India uses ₹ with lakh and crore digit grouping (for example ₹1,00,000) and IST by default; US uses $ and Eastern time. The user can override the grouping style; the underlying value and unit are always in the accessible name.

## 6. Key user journeys

Eight journeys cover the spec's §7 flows and the plan's first slice. They are also the Phase 4 end-to-end and accessibility test scripts (§8). Step lists are the happy path; §6.2 gives the state behaviour. Journeys 3 and 8 are the first to be built, because the Phase 1 slice (`position-sizer` through the API and read-only MCP) and the MCP login test (ADR-005) already exist as targets. J5 needs Trading and paper execution (Plan Phase 6) and comes later.

### 6.1 Journeys and steps

| # | Journey | Workspaces | Steps | Done when |
|---|---|---|---|---|
| J1 | Ask a research question and get cited results | AI, Research | 1) Open AI or press Ctrl/Cmd+K and type `?`. 2) Confirm market chip (India or US). 3) Ask, for example, for a company's latest results against peers. 4) Router shows its plan (agent, tools, estimated cost); cheap read-only plans run at once, others wait for a click. 5) Steps stream in the run inspector. 6) Answer arrives with numbered citations; each opens a source card (document, date, licence flag). Figures carry source badges; the response carries a policy chip. 7) Save as report, thesis or watchlist item. | Every number in the answer has a badge and a citation; the policy result is shown; the report is in the artifact library and opens by link from MCP |
| J2 | Run a market-regime workflow | Market, Workflow Builder, Automation | 1) Market, Regime, "Run market-regime-daily". 2) Choose India or US. 3) Preview the graph: each node with its data needs and entitlement; blocked India nodes are listed with the unblock step. 4) Run; a job ID appears in the run tray. 5) Nodes change state live. 6) Open the report: regime, breadth, top risk, with partial-result notes. 7) Optionally "Schedule this" which opens the Automation builder pre-filled. | A report exists whose every section is either filled, skipped with a reason, or blocked with a reason; the run is replayable on frozen data |
| J3 | Size a position | Risk (first slice) | 1) Risk, Sizing, "Position size". 2) Choose instrument; market profile supplies lot size and tick. 3) Enter account equity, risk percent, entry and **stop (user-entered)**. 4) See result: quantity or lots, money at risk, formula and every input (class A2). 5) Save result (versioned). 6) Open the same result from the API or MCP by ID. | Result matches the hand-checked example (1,000,000 × 1% ÷ 50 = 200 shares; inputs from the ADR-003 fixture, with the same 200-share result in ADR-005); the saved result is readable through MCP |
| J4 | Backtest, then paper trade | Quant Lab, Risk, Trading | 1) Quant Lab, Strategies, new typed strategy. 2) Validate. 3) Backtests: pick data version, split into in-sample, validation and held-out, pick cost profile. 4) Run as a job. 5) Results with a "Hypothetical, private" banner: drawdown, exposure, turnover, benchmark, costs, sample size, uncertainty, parameter sensitivity, source manifest. 6) Independent review (reviewer agent) and robustness checks. 7) "Promote to paper" opens a deployment preview in Trading. 8) Risk checks run; the approval inbox receives the preview. 9) After approval the same strategy file runs in paper; a divergence monitor compares fills with the backtest. | One strategy file ran in backtest and paper with comparable fill assumptions (Plan Phase 6 exit); no path leads to live |
| J5 | Approve a proposed order | Approval inbox, Trading | 1) A strategy, workflow or agent creates an immutable order preview; it lands in the inbox (count changes, announced). 2) Open: instrument, side, quantity, price type, estimated costs, the independent risk checks with pass or fail and the limit, data freshness, mode badge. 3) Choose Approve, Reject, or Modify (creates a new preview). 4) Anything beyond paper needs step-up authentication. 5) Order enters its state machine; fills appear in Orders and fills; the Journal receives the record. | The approval was a human act in the shell, never by the agent or automation that proposed it; the order carries the preview hash; with gates inactive the only target is the mock broker or paper |
| J6 | Build an automation | Automation, Workflow Builder, Risk | 1) Automation, Templates (or describe it in words). 2) The builder extracts objective, universe, horizon, risk and permissions; it asks for any missing material constraint. 3) Review the generated contract: workflow and version, trigger (exchange calendar, timezone), inputs, permissions (default read-only or paper), limits (runs, model calls, cost), outputs, failure rule. 4) Validate (DRAFT to VALIDATED), run a dry run on frozen data. 5) Confirm; an immutable version is saved and goes ACTIVE. 6) Watch run history; pause, resume, cancel. | The automation survives closing the tab; a stale-data failure moves it to BLOCKED with a reason; a natural-language message alone never enabled live (spec §6) |
| J7 | Connect a broker key | Integration | 1) Integration, Brokers, choose a broker. 2) Choose scope: **read-only** (default). The order scope is shown and locked (G16). 3) Read what the broker's terms let Finbuzz store and display; the page shows the rights flags that will apply to its data. 4) Open the secure settings page and enter the key there; it is never typed into chat or sent through MCP. 5) "Test connection" runs one read-only call. 6) Status shows scope, last check, expiry and a Revoke button. | Key is stored encrypted and never displayed again or logged; a revoke test removes access; holdings import works read-only |
| J8 | Connect the MCP server to Claude Code or Codex | Integration | 1) Integration, MCP and tokens. 2) Page shows the server address (the token audience) and whether it is local only. 3) Create a personal access token with scopes (today `research:read`, and `paper:write` only on request; other scopes are proposed, not built). 4) Choose the client; the page shows a snippet that refers to the token by environment-variable name, never the token itself. For Codex it also shows the per-tool approval setting needed so read-only tools can run unattended. 5) Run "Test connection": it shows tools visible to that token, the last accepted and rejected requests, and a sample read-only call. 6) Revoke or rotate at any time. | A real Claude Code and Codex client each complete a read-only call with that token; a write call with a read token is refused and no order is recorded (ADR-005 evidence) |

The browser sign-in flow (consent, token refresh, revocation) is **not verified** ([ADR-005](../decisions/ADR-005-mcp-auth.md), "Not covered"). J8 above describes the interim token path. When Phase 2 builds the authorization server, step 3 becomes a "Connect" button that opens the client's own browser login; the page then shows granted scopes and consent time.

### 6.2 State behaviour per journey

Statuses are those of §4.1. "Empty" means the user has no data or objects yet; the other four columns map to `stale`, `not_entitled`, `blocked_policy` and `blocked_gate`.

| # | Empty | Loading | Stale data | Not entitled | Blocked by policy or gate |
|---|---|---|---|---|---|
| J1 | AI home shows suggested prompts built only from capabilities the tenant can run, and a "Connect data" card when no provider is connected. India questions on synthetic data say so in the first line | Plan appears at once, steps stream with a skeleton for the answer; partial text is kept if the run is cancelled; a live region announces "Step 3 of 5" | Figures older than the freshness limit keep their value with a Stale label and as-of time; the answer states the oldest figure used; a "Refresh" button appears only if the tenant is entitled | The missing source is named ("No licence for exchange filings on this plan"); the answer continues with what it has, marked incomplete, with a link to Integration | "Should I buy X" is an A4 block card with allowed alternatives; "what did X report" is allowed (A1) |
| J2 | "No runs yet" with a button to run on the synthetic fixture and a list of the nodes needing data | DAG with per-node states (queued, running, done, skipped, blocked); job in the run tray | Report older than the last session shows "As of" and a Rerun button; stale input nodes are flagged individually | Nodes needing an unlicensed feed show "skipped: not entitled"; the report is `partial` | Exposure-posture output is a policy block (A4) for non-founder users; India nodes with no verified method show `blocked_unverified` with the ledger reason and unblock step, never a value |
| J3 | Form with defaults from the risk policy; no instrument selected; "Enter a price manually" is offered | Result is near-instant; if instrument data is slow, the form stays editable and the result slot shows a skeleton | Lot size or tick older than the instrument master's validity is flagged with its date | No price entitlement: manual price entry stays available and is badged User-supplied | Asking the tool to suggest a stop is blocked (G7): "Enter your own level"; user-entered levels compute normally |
| J4 | Quant Lab shows a "Start from a hypothesis" card and the pipeline stages (candidate to review); no strategies yet | Long job with progress by phase; cancel allowed; reproducibility info (data version, parameters) shown from the start | The data version is pinned; a newer version produces an "Update available, results will change" notice, not silent recompute | If the data source's flag bars simulation (NSE data policy 7.4; Kite terms bar mock trading apps), the run is refused with the flag named and the allowed sources listed. India cost schedule not yet verified is shown as a blocked cost profile | Results carry "Hypothetical, private" (Test B); Share and public export are absent; "Promote to live" does not exist; shared paper is locked (G11) |
| J5 | "Nothing waiting for you" | Preview opens at once from a stored snapshot; risk checks that are still running show as pending and block Approve | Preview older than the quote lifetime disables Approve and offers "Revalidate", which creates a new preview | Without an execution entitlement the preview is read-only | Gate inactive: Approve is replaced by "Send to mock broker" with the gate chip (G12/G13). Risk check failed: Approve is hard-disabled and lists each failure. Kill switch engaged: banner and all approvals disabled |
| J6 | Template gallery by family; "Describe it" input | Validation shows each check as it completes; dry run is a job | A rule such as "pause if data stale" is visible in the contract; a firing moves the automation to BLOCKED with the stale input named | Template shows its required entitlements; Validate stays disabled until they are met | "Live" in the mode selector is locked (G12, G13). Scheduled model reasoning with no authorised server credential shows "needs an API key" (a client subscription does not power the backend, Plan §4) |
| J7 | "No brokers connected" with the supported list and what read-only gives | Test connection shows a spinner and then the one call made | Expired session or token is shown with the date and a Reconnect action; imported holdings keep their as-of time | If the provider's terms forbid storing or showing its data (Kite terms; Upstox display ban and paused business onboarding), the broker is labelled "read-only display to you only, no storage" or "not available", with the clause named | Order scope disabled (G16, G12) |
| J8 | "No tokens yet" with the client choices | Test connection lists each check as it runs | Token shows expiry and "last used"; an expired or unused token is flagged | A scope the plan or gate does not allow is listed and disabled; `paper:write` is shown disabled, with its reason, for a tenant that has no paper account | Remote access: while the server is local only, the page says "Local only; internet access needs deployment approval". Write tools always sit behind the approval rule (ADR-005) |

## 7. Web and MCP parity

Plan rule 9: a feature in only one of the two fails CI unless it is a listed exception. The web and the MCP server are two clients of one API (spec §1), so parity is a property of the API: every operation a workspace needs exists as an API operation first, and the MCP group below exposes it. The MCP group names are spec §9's suggested namespaces (design concepts; real tool identifiers must be valid for the SDK and clients). API resource names are proposals for `system-design.md` and `data-contracts.md` (both planned).

### 7.1 Parity table

| Workspace | API resource groups (proposed) | MCP tool group (spec §9) | Must exist so nothing is web-only | Exceptions (§7.2) |
|---|---|---|---|---|
| AI | `capabilities`, `agents`, `skills`, `runs`, `threads`, `prompts` | discovery; agents / skills | Search and describe capabilities; invoke an agent or skill and get a run ID; read run status, inputs, outputs, cost and provenance; list prompts | X9 (reasoning engine differs); X11 |
| Research | `instruments`, `filings`, `research-reports`, `screens`, `watchlists`, `scenarios` | market / research; screeners | Resolve an instrument; fetch cited filings and facts; run, compose and save a screen; save a watchlist or thesis; every result returns its policy class and source badge data | X8 (charts) |
| Market | `market-reports`, `regimes`, `calendars`, `news` | market / research | Run market-regime workflows; read breadth, regime, macro, calendars, news items with timestamps | X8 |
| Portfolio | `portfolios`, `portfolio-versions`, `holdings-imports`, `optimizations`, `rebalance-previews` | portfolios | Create a hypothetical portfolio; save and fetch versions; import holdings; analyse; preview a rebalance (preview only) | none |
| Integration | `providers`, `entitlements`, `data-status`, `broker-connections`, `credentials`, `mcp-tokens`, `budgets`, `usage` | integrations | Provider capability and status; entitlement and rights flags per provider; connection state; return a secure settings URL; revoke; read usage and budget | X2, X3, X4 |
| Automation | `automation-templates`, `automations`, `automation-runs` | automations | Create and validate; start, pause, resume, cancel; job status; run history; the same lifecycle states and BLOCKED reasons | X5 (live mode locked on both) |
| Workflow Builder | `workflows`, `workflow-versions`, `workflow-runs`, `replays` | workflows / reports | List and run; save a version from a typed spec; validate; diff against upstream; replay with frozen data | X7 (canvas) |
| Agent Studio | `agents`, `skills`, `packages`, `skill-proposals`, `marketplace-listings` | agents / skills; developer (privileged) | Inspect agent definitions and tests; propose, review and test a skill in a sandbox; list and install first-party packages | X5 for marketplace publishing |
| Quant Lab | `strategies`, `strategy-versions`, `backtests`, `experiments`, `engines` | strategies / backtesting | Create, validate and save a strategy; run and compare simulations; fetch results with data version, costs, uncertainty and source manifest | X8; results stay private on both surfaces |
| Trading | `paper-accounts`, `order-previews`, `orders`, `fills`, `broker-status`, `activation-gates`, `approvals` | trading | Paper preview, submit and cancel; read order state and broker status; list approvals; read gate state | X1, X5, X6 |
| Risk | `risk-policies`, `risk-checks`, `sizing`, `exposure`, `kill-switch` | risk | Evaluate an order or portfolio; run sizing; inspect limits and exposure; engage the kill switch | X6 |
| Journal | `journal-entries`, `memory`, `postmortems`, `digests` | memory / journal | Scoped facts, theses, trade history and postmortems; export and delete memory | none |
| Global | `reports`, `artifacts`, `approvals`, `notifications`, `usage`, `activation-gates` | workflows / reports; discovery | Fetch and export an artifact by ID; read usage and gate state on every response | X4 |

Resources and prompts follow the same rule: portfolios, strategy specs, research, trade memory, risk policies, workflows, automations, job results and reports are MCP resources (spec §9) and are the same objects the web opens by link.

### 7.2 Named exceptions

An exception is a reviewed entry in a parity-exceptions file with an ID, a reason and the compensating path. Proposed initial list:

| ID | What differs | Reason | Compensating path |
|---|---|---|---|
| X1 | **Live order approval is web-only.** MCP can create a proposal, list approvals and read status, but cannot approve a live order | Approval UI must sit outside untrusted model content (spec §9; Plan rule 6). An agent cannot approve itself | Proposal appears in the web approval inbox |
| X2 | **Credential entry is web-only.** MCP returns a secure settings URL and never accepts a key | Keys must not pass through model context or logs (Plan §9; spec §9) | Settings URL in the tool result |
| X3 | **OAuth consent and token creation are browser-only** | Consent is a human act in a browser (ADR-005; spec §9) | MCP clients start the login themselves; Integration page lists and revokes tokens |
| X4 | **Billing, team administration and personal interface settings** (density, theme, shortcuts) are web-only | No financial research function; not part of the capability ledger | None needed |
| X5 | **Activation records are created only by the founder in the web, with step-up authentication.** MCP reads gate state only | An activation is a legal, cost and business decision (ADR-006) | Gate state is in every relevant MCP response |
| X6 | **Kill switch: engaging works on both; releasing is web-only with step-up** (proposal) | Stopping is the safe direction and should be reachable anywhere; restarting is a risk decision | MCP tool "engage" and status |
| X7 | **Drag-and-drop canvas editing is web-only** | A pointing interaction. The graph is a typed, versioned spec behind the same operations | MCP creates and edits workflow versions as a typed spec; the web offers an outline editor without dragging (WCAG 2.5.7) |
| X8 | **Chart rendering is web-only** | Visual encoding | MCP returns the data series, an artifact reference and a text summary; the web chart has a table and text alternative (§8.1) |
| X9 | **Reasoning engine.** In the web, reasoning uses backend inference; in MCP, the user's own client model does the reasoning and may call backend model work separately (spec §9). Conversation threads live in the web; an MCP client keeps its own history | By design | Runs, artifacts and saved objects are shared, so work started in one surface continues in the other |
| X10 | **Developer tools are privileged on both surfaces** | Maintainer role needed (spec §3 division 20) | Same role check in both |
| X11 | **Command palette and keyboard shortcuts** are web-only | Interface aids | MCP discovery tools |

MCP-only: the client LLM's own reasoning (X9) and, where the optional CLI or SDK exists, those clients; both use the same application services (spec §1).

### 7.3 How CI enforces parity

1. **Registry metadata.** Every API operation is registered with `surfaces` (web, mcp), `side_effect` (read, mutating, destructive, irreversible), `scope`, `gate`, `policy_class` and an optional exception ID. A tool with no scope fails CI (ADR-005 consequence).
2. **Enumeration test.** The test lists OpenAPI operations and MCP tools. An operation with `web` but no `mcp` and no exception fails. Adding an exception needs review.
3. **No private web endpoints.** A Playwright run records every network request from the J1 to J8 scripts; each must match a registered public operation.
4. **Journey parity.** J3 (sizing), J4 (backtest results) and J2 (regime report) each run once through the web and once through an MCP client on the same fixture. Result bodies must be equal after removing run ID and timestamps; badge and policy fields must be equal, too.
5. **Status parity.** For each status of §4.1, a fixture provokes it; the web screen and the MCP result must carry the same status and reason code.
6. **Access-path test (PAR-5 in §8.4).** Every non-internal ledger entry has a registered `ui_home` and an MCP route; an entry added by the upstream sync check fails CI until classified (Plan §6).

## 8. Accessibility, performance and mobile acceptance criteria

Plan §6 Phase 4 closes only when "parity, accessibility, speed and mobile checks pass". Each check below is written so a script or a named manual procedure gives pass or fail. The standard is **WCAG 2.2 level AA**. Automated tools find only part of the problems, so every release also needs the manual rows. **Numeric performance budgets are proposed targets** taken from common web-vitals thresholds and judgement; Phase 4 calibrates them on reference hardware and records any change as a decision.

Test matrix for visual and accessibility checks: 2 themes × 3 densities, plus the colour-vision-safe palette and forced-colors mode, on the J1 to J8 screens and on every state of §4.1.

### 8.1 Accessibility (WCAG 2.2 AA)

| ID | Criterion (WCAG reference) | How tested | Pass |
|---|---|---|---|
| A11Y-1 | No automatically detectable violations | axe-core through Playwright on every route, state and matrix cell | 0 serious or critical violations |
| A11Y-2 | All of J1 to J8 work from the keyboard alone; no trap; logical order; skip links (2.1.1, 2.1.2, 2.4.1, 2.4.3) | Playwright keyboard-only scripts; manual tab-through of the shell | Scripts finish; command palette, menus, tables, charts and dialogs operable |
| A11Y-3 | Focus is visible and never fully hidden (2.4.7, **2.4.11 Focus Not Obscured**) | With top bar, gate banner and run tray all present, tab through a long table and a form; check the focused element's box against sticky elements | Focus ring at least 2 px and 3:1; focused element is never completely covered; scroll-padding set for sticky regions |
| A11Y-4 | Contrast (1.4.3, 1.4.11) | Unit test over the token file for every theme × density × palette; visual sample check of charts | Text 4.5:1, large text 3:1, UI parts and chart marks 3:1 |
| A11Y-5 | **Target size minimum 24 by 24 CSS px** (2.5.8), including Dense | Script measures bounding boxes of every interactive element in Dense at 100% | None below 24 px, unless the spacing exception applies |
| A11Y-6 | **Dragging has an alternative** (2.5.7) | Perform every drag action (canvas nodes, column reorder, layout) with single click or keyboard | Each has a keyboard or single-pointer route; the Workflow Builder has an outline editor |
| A11Y-7 | Reflow, resize, spacing (1.4.10, 1.4.4, 1.4.12) | 320 px viewport and 400% zoom; text-spacing bookmarklet or CSS override | No loss of content or function; data tables and charts may scroll inside their own container, which is keyboard-focusable |
| A11Y-8 | **Charts have text alternatives**: name and one-sentence summary (what, range, source, latest value); a "View as table" with the plotted data; keyboard navigation of points with values read out; no colour-only encoding; tooltips dismissible, hoverable and persistent (1.1.1, 1.4.1, 1.4.13) | Per chart type, fixture asserts the table equals the plotted series; screen-reader run; greyscale screenshot | Table matches series; points reachable; series distinguishable in greyscale |
| A11Y-9 | Tables: header cells, sortable headers as buttons with `aria-sort`, virtualised tables expose total rows and position (1.3.1, 4.1.2) | DOM assertions and screen-reader check on a 10,000-row table | Screen reader reports row *n* of *N* and column header |
| A11Y-10 | Live changes: status messages announced politely; auto-updating content can be paused (4.1.3, 2.2.2) | Fixture with streaming prices and job updates; check live-region content and rate | Approval count, job completion and errors announced; at most one announcement per region every 5 s (proposed); pause control present |
| A11Y-11 | Authentication and entry (**3.3.8 Accessible Authentication**, 3.3.7 Redundant Entry) | Sign-in, token page and J6 builder with a password manager and paste | No puzzle or memory test; paste allowed in token fields; nothing asked twice in a flow |
| A11Y-12 | **Colour is never the only signal** (1.4.1) | Greyscale screenshot of fixtures for gain and loss, Stale, Synthetic, Not entitled, blocked, gated, SIM, PAPER, LIVE | Every pair is distinguishable by icon and text |
| A11Y-13 | Screen reader journeys | Manual: J1 to J8 with NVDA on Windows, VoiceOver on macOS and iOS, once per release | Each completed; failures logged as defects |
| A11Y-14 | Motion and flashing (2.3.1, user setting `prefers-reduced-motion`) | Toggle the OS setting; scan transitions | No animated number ticking when reduced; nothing flashes more than 3 times a second |
| A11Y-15 | Forced colors and high contrast | Windows forced-colors screenshots | Borders, focus ring and mode badges remain visible |
| A11Y-16 | Time limits (2.2.1): an order preview's expiry is essential, so it is a documented exception, and its remaining time is shown and announced | Fixture with an expiring preview | Remaining time visible and announced; "Revalidate" reachable by keyboard |

### 8.2 Performance (proposed targets)

Lab conditions: a mid-range laptop profile with 4× CPU slowdown and a fast-4G network profile, plus field measurement at the 75th percentile once real users exist. Backend latency is excluded unless stated; the model's own response time is never counted.

| ID | Criterion | How tested | Target |
|---|---|---|---|
| PERF-1 | Core web vitals on the shell and each workspace landing screen | Lighthouse CI in lab; field RUM later | LCP ≤ 2.5 s, INP ≤ 200 ms, CLS ≤ 0.1 |
| PERF-2 | JavaScript weight | Bundle analysis in CI | Initial route ≤ 250 KB gzip; each workspace chunk lazy-loaded, ≤ 200 KB gzip; chart, canvas and editor libraries load only on routes that use them |
| PERF-3 | **Large tables** | Fixture of 10,000 rows × 20 columns (a screener result) | Virtualised, at most 200 row elements in the DOM; first render ≤ 1 s after data arrives; sort or filter ≤ 300 ms client-side or a skeleton within 100 ms and result ≤ 1 s server-side; keyboard row move ≤ 100 ms; p95 frame time ≤ 33 ms while scrolling |
| PERF-4 | Charts | Fixture series of 5,000 and 120,000 points | 5,000 points interactive; larger series downsampled preserving highs and lows, and the text says "showing 2,000 of 120,000 points"; the table alternative is paginated |
| PERF-5 | AI and job feedback | Timed from submit | Plan or first step event visible ≤ 2 s after the API accepts the request; run tray update ≤ 2 s after a state change |
| PERF-6 | Live widgets | 5 streaming widgets on one page for 10 minutes | Updates batched to at most 4 a second per widget; no main-thread task over 200 ms |
| PERF-7 | Theme and density switch | Timed in browser | ≤ 100 ms, no reload, CLS 0 |
| PERF-8 | Command palette | Timed with the full capability registry | Opens ≤ 100 ms; results ≤ 200 ms from a local index |
| PERF-9 | Approval preview | Opens from the inbox | ≤ 1 s from a stored snapshot |
| PERF-10 | Session memory | Heap snapshot before and after 8 hours with tray and three live widgets | Growth ≤ 50 MB |

### 8.3 Mobile and narrow screens

Mobile is for monitoring, approving, capturing and reading. Heavy authoring is desktop-first, but **no capability is removed or hidden** on a small screen; it is listed with "Edit on a larger screen".

| Workspace | Phone behaviour |
|---|---|
| AI, Market, Portfolio (read), Journal, Integration (status and revoke), approval inbox, run tray | Full function |
| Risk | Read, size a position, engage the kill switch |
| Research, Quant Lab results, Trading orders and fills | Read and light actions; strategy editor and parameter sweeps are desktop-first |
| Workflow Builder canvas, Agent Studio editing, Automation builder | Read-only view and run or pause controls; building is desktop-first |

| ID | Criterion | How tested | Pass |
|---|---|---|---|
| MOB-1 | Layout at 320, 360, 390, 768, 1024 and 1440 px | Playwright viewport matrix with screenshots and axe | No horizontal page scroll except in data containers; no clipped controls |
| MOB-2 | Navigation: bottom bar with AI, Market, Portfolio, Approvals, More; the other workspaces under More; context panel becomes a sheet | Manual and scripted | All 12 workspaces reachable in at most two taps |
| MOB-3 | Touch targets: Comfortable forced on phones | Bounding-box script | Targets ≥ 44 px (and never < 24 px) |
| MOB-4 | Tables on phones: pinned first column with horizontal scroll, or a card view that shows every column's content | Fixture asserting the card view contains each column | No data lost in card view |
| MOB-5 | Orientation and zoom (1.3.4, 1.4.4) | Rotate; pinch zoom | Both orientations work; zoom not disabled |
| MOB-6 | Approvals on a phone: the whole preview, risk checks and mode badge visible at 360 px without sideways scroll; step-up authentication works with the platform's biometric or passkey; Approve is not adjacent to Reject | J5 script at 360 px | All visible; confirm step present; live approval remains disabled while gates are inactive |
| MOB-7 | Network and offline | Fast-4G profile; go offline | LCP ≤ 4 s on the phone profile (proposed); offline banner shown; **no approval or order action is queued offline** |
| MOB-8 | Browser support | Matrix run in CI | Latest two major versions of Chrome, Firefox, Safari and Edge on desktop; Safari on iOS; Chrome on Android |

### 8.4 Parity, coverage and honesty checks

| ID | Criterion | How tested | Pass |
|---|---|---|---|
| PAR-1 | No web-only operation without an exception (§7.3 items 1 and 2) | Enumeration test | 0 unlisted |
| PAR-2 | No private web endpoints (§7.3 item 3) | Network-log test of J1 to J8 | Every request maps to a registered operation |
| PAR-3 | Journey parity J2, J3, J4 (§7.3 item 4) | Web run versus MCP run on one fixture | Results equal |
| PAR-4 | Status parity for all §4.1 statuses (§7.3 item 5) | Fixtures, including a `blocked_unverified` capability taken from a ledger blocker | Same status and reason code on both |
| PAR-5 | **Every capability has an access path** | Join of `capabilities.json` to the registry's `ui_home` and MCP route; internal and maintainer entries carry a documented reason (§2.4) | 0 unclassified of 123; entries found later by the upstream sync check fail CI until classified |
| PAR-6 | **A source badge on every figure** | DOM test: every numeric figure has a badge itself or an ancestor column or series badge | 0 figures without |
| PAR-7 | **Gates hold in the UI** | With all gates inactive, a script walks Trading, Automation, Agent Studio and Integration and attempts each locked action | Each locked control has a gate chip and drawer; no request reaches a real broker or carries an order-scope credential; leaderboard and marketplace-strategy calls return `blocked_gate` |
| PAR-8 | **A4 never renders for non-founder users** on web or MCP; Test B statements are blocked | Policy fixtures through every workspace and tool group | 0 A4 or performance-claim leaks; every block logged with class, reason, rule version |
| PAR-9 | Honest status chips | Fixture: capability with `runnable` false cannot show a Run control as enabled without a Synthetic or Mocked label | 0 mismatches against the ledger flags |

## 9. Sitemap

Dashed outlines mark screens or options that are **restricted by activation gate** (§4.3). Solid lines are navigation; dotted lines are hand-offs between workspaces.

```mermaid
flowchart LR
  shell["Finbuzz shell"]
  shell --> glob["Global elements: command palette, market and account switcher, source badges, policy chips, cost meter, run tray, gate banners"]
  shell --> inbox["Approval inbox"]
  shell --> lib["Artifact library and reports"]
  shell --> acct["Account menu: settings, billing, team, density, theme"]

  subgraph grp_understand["Understand"]
    subgraph ws_ai["1 AI"]
      ai1["Conversation"]
      ai2["Run inspector"]
      ai3["Agent picker"]
      ai4["Prompt library"]
      ai5["Thread history"]
    end
    subgraph ws_research["2 Research"]
      r1["Instrument"]
      r2["Screeners"]
      r3["Events and flows"]
      r4["Income"]
      r5["Derivatives and pairs"]
      r6["Charts"]
      r7["Scenarios"]
    end
    subgraph ws_market["3 Market"]
      m1["Regime"]
      m2["Breadth and uptrend"]
      m3["Macro and calendars"]
      m4["News and catalysts"]
      m5["Sectors and themes"]
      m6["Crypto"]
    end
  end

  subgraph grp_plan["Plan and test"]
    subgraph ws_portfolio["4 Portfolio"]
      p1["Holdings"]
      p2["Construction"]
      p3["Rebalance preview"]
      p4["Income review"]
      p5["Reviews"]
    end
    subgraph ws_quant["9 Quant Lab"]
      q1["Pipeline"]
      q2["Strategies"]
      q3["Backtests"]
      q4["Robustness"]
      q5["Experiments"]
    end
    subgraph ws_risk["11 Risk"]
      k1["Policies"]
      k2["Sizing"]
      k3["Checks"]
      k4["Exposure and heat"]
      k5["Exit rules"]
      k6["Kill switch"]
    end
  end

  subgraph grp_operate["Operate"]
    subgraph ws_trading["10 Trading"]
      t1["Trade plans"]
      t2["Paper accounts"]
      t3["Order tickets and previews"]
      t4["Orders and fills"]
      t5["Reconciliation"]
      t6["Live modes: human-approved and automated"]
      t7["Shared paper accounts"]
      t8["Leaderboards"]
    end
    subgraph ws_auto["6 Automation"]
      au1["Templates"]
      au2["Builder"]
      au3["My automations"]
      au4["Run history"]
      au5["Budgets"]
      au6["Live mode option"]
    end
    subgraph ws_journal["12 Journal"]
      j1["Trades and theses"]
      j2["Postmortems"]
      j3["Performance digests"]
      j4["Practice"]
      j5["Memory"]
    end
  end

  subgraph grp_build["Build and connect"]
    subgraph ws_wf["7 Workflow Builder"]
      w1["Library"]
      w2["Canvas and outline editor"]
      w3["Versions and diffs"]
      w4["Replay"]
    end
    subgraph ws_studio["8 Agent Studio"]
      as1["Agents"]
      as2["Skills catalogue"]
      as3["Packages"]
      as4["Skill designer, privileged"]
      as5["Developer health, privileged"]
      as6["Marketplace: first-party packages"]
      as7["Marketplace: publish for others"]
      as8["Marketplace: strategies"]
    end
    subgraph ws_integ["5 Integration"]
      i1["Providers and licences"]
      i2["Data status"]
      i3["Provider health"]
      i4["Brokers: read-only"]
      i5["Brokers: order scope"]
      i6["MCP and tokens"]
      i7["Model keys and budgets"]
      i8["Engines"]
    end
  end

  shell --> ws_ai
  shell --> ws_research
  shell --> ws_market
  shell --> ws_portfolio
  shell --> ws_quant
  shell --> ws_risk
  shell --> ws_trading
  shell --> ws_auto
  shell --> ws_journal
  shell --> ws_wf
  shell --> ws_studio
  shell --> ws_integ

  r2 -.-> p2
  r1 -.-> j1
  q3 -.-> t2
  t3 -.-> k3
  t3 -.-> inbox
  au3 -.-> inbox
  m1 -.-> au1
  w1 -.-> au2
  t4 -.-> j1

  classDef gated stroke-dasharray: 6 3,stroke-width:3px
  class t6,t7,t8,au6,as7,as8,i5 gated
```

Gate references: `t6` G12 and G13; `t7` G11; `t8` rule 1 of the output policy and G11; `au6` G12 and G13; `as7` public sharing (ADR-006 item 3); `as8` G14; `i5` G16.

## 10. Discrepancies, open questions and next owner

### 10.1 Discrepancies recorded, not silently resolved

| # | Discrepancy | Handling here |
|---|---|---|
| D1 | Spec §3 proposes 17 navigation items; Plan §2 fixes 12 areas | Mapped in §2.1; the 12 govern |
| D2 | [regulatory-gates §9](../research/regulatory-gates.md) says "Not built" for public paper trading (row 11), automated live for others (row 13) and the strategy marketplace (row 14); [ADR-006](../decisions/ADR-006-engineering-scope-vs-activation.md) and Plan §13 (later, founder-approved) say all are built and disabled | This document follows ADR-006. The "default software control" column of §9 should be read as "disabled", and the regulatory-gates owner should align the wording |
| D3 | Output policy rule 1 forbids rankings on trading results; ADR-006 lists leaderboards among built-but-disabled features | Built on synthetic data only, visible to no real tenant; the API returns `blocked_gate` (§4.3). Counsel's answer decides whether it can ever be activated |
| D4 | The ledger has no web home for a capability; some upstream groups are mixed (`meta`, `advanced-satellite`) and two skills sit in `trade-planning` though they are research tools | Per-ID mapping in §2.2; a `ui_home` field in the registry and PAR-5 close the gap. The ledger itself is not edited here |
| D5 | The master spec has no accessibility, density or performance requirements | §§5 and 8 are new design choices (WCAG 2.2 AA is the chosen standard), flagged as proposals |
| D6 | `exposure-coach` belongs to the `market-regime` group but its output is a posture percentage | Surfaced in Risk. Output class is A4 for non-founder users (`blocked_policy`) and its India inputs are `blocked_unverified`; it is not an activation gate |

### 10.2 Open questions for the founder and reviewer

1. Founder private view of A4 content (§4.4): is a labelled, non-shareable view acceptable, and does "founder" include designated test accounts? Regulatory-gates §10 says "other than the founder".
2. May first-party skill and workflow packages be installable before any activation (§4.3), given that public sharing stays off?
3. Kill switch (X6): is "engage anywhere, release only in the web with step-up" the right split?
4. Default density: Standard on desktop and Comfortable on phones assumed. Any workspace that should default to Dense?
5. Mobile live approval: allowed with step-up once G12 is active, or desktop only? (Disabled in any case until activation.)
6. Stale-data thresholds per data type and market belong to the market profile in `data-contracts.md`, not here. They are needed before PERF and J-state tests can be written.
7. The execution state machine and system design are not yet written (planned in Plan §6); Trading screens and the order-preview fields here must be reconciled with them.
8. Open research Q-1 to Q-3 ([PROJECT_CONTEXT.md](../../PROJECT_CONTEXT.md)) change what the licence badge must display (AI-processing right, redistribution through MCP) and which broker scopes exist.

### 10.3 Not covered

Visual design (colour values, type, brand, motion), copy beyond the sample wording above, billing and team-administration screens, languages other than English, and the design-system component inventory. These belong in the Phase 4 design-system work.

### 10.4 Next owner

Codex to review (scope: §4 gate behaviour, §7 exceptions, §2.2 mapping). The Phase 0 owner records the entry in the shared log and project context; this task wrote only this file. Phase 4 builds from here once the Phase 2 contracts are stable.
