# System design

Status: proposed for Phase 1, Codex review pending. Date 2026-12-15. Builds on [Plan §5](../../Plan/Plan.md), decisions [ADR-001 to ADR-006](../decisions/) and the audit in [upstream-audit.md](../research/upstream-audit.md). Where a statement is tested, it names the experiment; everything else is design intent.

## 1. Shape

A **modular monolith with isolated workers**. One Python API owns identity, tenants, permissions, the output policy gate and the capability registry. The web app and the MCP server are thin front ends over that API, so a feature cannot exist in only one of them. Modules have enforced boundaries so a module can be split out later; nothing is split now.

```mermaid
flowchart LR
  Web[Web app] --> API
  MCP[MCP server] --> API
  API[Shared API: identity, tenant, scopes, output policy, activation gates] --> REG[Capability registry]
  API --> HAR[Harness: router, context, memory, citations, budgets]
  HAR --> RT[Runtimes: deterministic, light agent, LangGraph, Deep Agents, Claude SDK]
  API --> JOBS[Jobs module: DBOS on PostgreSQL]
  HAR --> CAP[Capability wrappers: 81 skills, 14 workflows]
  CAP --> SBX[Script sandbox: no network by default]
  CAP --> DATA[Data engine: provider adapters, licence flags, provenance]
  DATA --> PROV[(Providers: licensed, BYOK, fixtures)]
  API --> FIN[Finance core: screens, portfolio, backtest]
  FIN --> RISK[Independent risk checks]
  RISK --> OMS[Order manager]
  OMS --> PAPER[Paper broker]
  OMS -. disabled by default .-> LIVE[Live broker adapters]
  API --> DB[(PostgreSQL: tenants, row-level security, pgvector)]
  API --> OBJ[(Object storage: artifacts)]
```

## 2. Modules and who may call whom

| Module | Responsibility | May call | Must not |
|---|---|---|---|
| `core` | Tenant, user, scope, audit log, activation records, cost meter | nothing above it | import any provider or runtime |
| `capabilities` | Registry of skills, workflows, agents, commands; wrappers that run upstream code | `providers`, `knowledge`, `sandbox` | call a broker |
| `providers` | One adapter per data source; licence flags; provenance | outside services via allowlist | return data without its rights |
| `harness` | Router, context assembly, memory, retrieval with citations, runtimes | `capabilities`, `memory`, `providers` | place orders |
| `finance` | Screens, portfolio maths, optimiser, backtest engine ([ADR-004](../decisions/ADR-004-backtest-engine.md)) | `providers` | use a model to compute a result |
| `execution` | Order state machine, risk checks, paper and live adapters | `finance`, `providers` | be reachable from `harness` except through the approval service |
| `workflows` | Durable jobs, schedules, approvals ([ADR-002](../decisions/ADR-002-durable-jobs.md)) | everything above through their public interface | be imported by anything |
| `apps/api`, `apps/mcp`, `apps/web` | Transport only | `core` plus public module interfaces | contain business rules |

An import-boundary test in CI enforces this table.

## 3. Rules that make it safe

1. **Upstream stays unmodified.** It is pinned at `314ee8b3`. India differences are versioned overlays with visible diffs (ADR-001: 3 skills as is, 40 adapter, 20 overlay, 18 reimplemented).
2. **Agents propose, code decides.** Calculations, risk checks and orders are plain tested code. A model cannot approve its own action, widen its scope or call a broker (tested pattern: [ADR-003](../decisions/ADR-003-agent-runtimes.md), approval stop and resume across a restart).
3. **Every figure carries its rights.** Source, time and flags for store, display, AI use and redistribution travel with the data ([data-contracts.md](data-contracts.md)). A record without rights cannot reach an output.
4. **Output policy gate** on every response from web, MCP and agents: class (data, calculation, commentary, security opinion) and performance-claim test ([regulatory-gates.md](../research/regulatory-gates.md) §10).
5. **Activation gates.** A restricted capability needs an activation record (who approved, when, evidence, expiry) before its flag does anything ([ADR-006](../decisions/ADR-006-engineering-scope-vs-activation.md)).
6. **Markets are profiles.** Calendar, time zone, currency, lots, ticks, price bands, fees, tax and settlement come from a market profile. No module names a country. Output always names its market (upstream outputs do not).
7. **Default is closed.** Workers have no network except an allowlist; paid providers are off; no live adapter is in the default build.

## 4. Data and tenancy

- PostgreSQL with row-level security on a `tenant_id` column in every tenant table, plus pgvector for retrieval. Tenant isolation is tested by attempting cross-tenant reads through every API path.
- Object storage (S3-compatible) for reports, run evidence and uploads; keys are tenant-prefixed.
- Redis only as a cache; nothing lives only there.
- User-supplied keys (BYOK) are encrypted with a key from a secret store; the application sees references, and logs never contain them.
- Memory is per tenant and per scope (user, workspace, strategy); upstream's file-based memory is imported, never shared.

## 5. Running a capability

1. Request arrives through web or MCP with a token and a market.
2. The API checks scope and activation gates and loads the capability record.
3. The wrapper builds inputs from the data engine (rights attached). Skills that need US-labelled inputs get them through the adapter or gateway ([E1](../decisions/ADR-001-upstream-integration.md)).
4. Deterministic skills run in the sandbox; model-led skills run in a runtime under a token and cost budget.
5. The output is normalised to the result envelope (status, market, class, sources) and passes the policy gate.
6. The result is stored with its evidence; the response cites sources.

## 6. Environments

| Stage | Where | Notes |
|---|---|---|
| Phase 0 to 7 | Local: Python 3.12, PostgreSQL, containers only when needed | Disk and memory are tight on the current machine; no VM until needed |
| Phase 8 rehearsal | Mumbai cloud region | About ₹9,641 a month (assumption); needs founder approval |
| Public release | Not built | Needs founder approval; no public deploy job exists until then |

## 7. Capacity and unknowns

Not measured: throughput, database growth, model latency and cost per real run, and sandbox start-up time. Phase 1 adds load checks. Choices that depend on them (when to move to Temporal, when to split a module) have named triggers in the ADRs.
