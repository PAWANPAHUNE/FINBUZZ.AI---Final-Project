# Data contracts

Status: proposed for Phase 1; Codex review pending. These are the typed objects shared by the API, harness, MCP and web app. Field names are final enough to write schemas against; types use Pydantic notation. Changes need an ADR and a migration.

## 1. Result envelope

Every capability, tool and API result is wrapped so a missing or blocked answer is never mistaken for a value.

| Field | Type | Meaning |
|---|---|---|
| `status` | One shared enumeration (below) | Never a bare null or a made-up number. E1 showed upstream failing closed without a benchmark: that is `not_evaluable`. The API, MCP and web app use these exact values; the web app adds only presentation ([web-ia.md](web-ia.md) §4.1) |
| `provenance_kind` | `licensed`, `byok`, `fixture`, `synthetic` | Independent of `status`: a result can be synthetic and also partial or stale. The web app's Synthetic and Fixture stamps read this field (web-ia §4.1); each is tested with `stale` and `partial` |
| `reason_code` | short stable code | Required unless `status` is `ok`. For example `no_benchmark`, `right_missing:ai_process`, `gate:G12`, `risk:max_position`, `budget:monthly_cap` |
| `market` | market id (`IN-NSE`, `IN-BSE`, `US-NYSE` ...) | Required. Upstream outputs lack it |
| `payload` | capability-specific, versioned schema | Absent unless `status` is `ok` or `stale` |
| `output_class` | `data`, `calculation`, `commentary`, `security_opinion` | Set by the policy gate, not by the capability |
| `sources` | list of `SourceRef` | Every figure traces to one |
| `as_of` | timestamp with zone | When the data was true |
| `capability` | id and version, plus upstream commit | Reproducibility |
| `run_id` | id | Links to stored evidence |
| `blocked` | optional `{gate, reason}` | When `status` is one of the `blocked_*` values |

**Status values.** `ok`; `partial` (a workflow finished with skipped or blocked nodes, each listed); `missing`; `stale`; `not_entitled`; `not_evaluable`; `provider_error` (provider failed or broke its contract); `error` (Finbuzz fault); `blocked_unverified` (held by a ledger blocker); `blocked_policy` (output policy gate); `blocked_gate` (activation gate); `blocked_risk` (independent risk check); `blocked_budget` (cost cap). Parity tests compare these values between web and MCP. A new value needs an ADR.

## 2. Provenance and rights

`SourceRef`: `provider`, `dataset`, `retrieved_at`, `licence_id`, `rights` and `hash` of the raw response.

`rights` (all required, default false):

| Flag | Meaning |
|---|---|
| `store` | May be kept in our database |
| `display_owner` | May be shown to the person who supplied the key or account |
| `display_others` | May be shown to other users |
| `ai_process` | May be sent to a language model |
| `derive` | Derived data may be kept or shown |
| `redistribute` | May leave the platform through API or MCP to others |
| `delay_min` | Required delay before display, in minutes |
| `paper_trading` | May drive simulated trading |
| `mcp_deliver` | May be returned to an MCP client. An MCP client sends results to its own model provider, which Finbuzz does not control, so this is separate from `display_owner` |
| `external_ai` | May be processed by a model that is not run under Finbuzz's own agreement (client-side models, BYOK model keys). Separate from `ai_process` |

Rule: a value reaches a user, a model or an export only if the flag for that use is true. **An unknown right is false.** Missing rights block the action and say why. Every MCP response needs `mcp_deliver` and `external_ai` on each source it contains, including owner-only records; `display_owner` is not enough. Where a provider's terms leave AI or MCP use unresolved (the Upstox position in [india-providers.md](../research/india-providers.md)), the flags stay false until written confirmation is recorded in the licence registry. Rights come from the licence registry ([providers.md](../registry/providers.md)), never from the adapter's own claim.

## 3. Market and instrument

`MarketProfile`: `id`, `calendar` (sessions, holidays, special sessions), `timezone`, `currency`, `lot_size_source`, `tick_rule`, `price_band_rule`, `fee_schedule_id`, `tax_schedule_id`, `settlement`, `index_universe_ids`, `symbol_rules`. India values need verified source files (blockers in the ledger).

`Instrument`: `instrument_id` (internal), `isin`, `market`, `symbol` (display only; may contain `&` or digits), `exchange_codes`, `type`, `lot_size`, `valid_from`, `valid_to`, `delisted_on`. All joins use `instrument_id`; tickers never key a record (upstream rejects `&` and rewrites `.`).

`Bar`: `instrument_id`, `date`, `open`, `high`, `low`, `close`, `volume`, `adjusted` (bool), `adjustment_factor_id`, `source`. Corporate actions are separate records so adjustment is reproducible.

## 4. Capability registry entry

Mirrors the ledger fields in [skills/README.md](../coverage/skills/README.md): `id`, `type`, `purpose`, `entrypoints`, `engine`, `data_needs`, `network`, `env_vars`, `side_effects`, `outputs`, `depends_on`, `us_assumptions`, `india_method`, `india_status`, `india_data`, `india_tests`, `policy_class`, `surface`, `integration`, `difficulty`, `blockers`. Added at runtime: `scope`, `activation_gate`, `runtime`, `version`. CI fails if a registered tool has no scope.

## 5. Strategy and orders

`StrategySpec` (one format for backtest, paper and live): `id`, `version`, `market`, `universe`, `signals` (named, with parameters and the data they read), `entry`, `exit`, `sizing`, `risk_limits`, `costs_ref`, `schedule`, `mode_allowed`. A change in logic is a new version (also an exchange rule for algos, [regulatory-gates.md](../research/regulatory-gates.md) §3.1).

`Order`: `client_order_id` (idempotency key), `strategy_id`, `mode` (`paper`, `live_human`, `live_auto`), `tenant_id`, `broker_id`, `user_class`, `instrument_id`, `side`, `quantity`, `type`, `limit`, `stop`, `state`, `risk_checks`, `approval_ref`, `activation_refs` (a list: every gate that applies to this order needs its own current record), `broker_order_id`, timestamps. States and transitions: [execution-state-machine.md](execution-state-machine.md).

`ApprovalRecord`: `id`, `subject` (order, activation, key use), `approver`, `scope`, `expires_at`, `evidence_hash`, `signature`. Agents cannot create one.

`ActivationRecord`: `id`, `gate` (G-number from [regulatory-gates.md](../research/regulatory-gates.md) §9, or an OP rule), `tenant_id`, `broker_id` (or `any`), `user_class` (founder, invited tester, registered client and so on), `execution_modes` (which of the five), `capability_ids`, `approved_by`, `approved_at`, `valid_from`, `expires_at`, `revoked_at`, `evidence` (counsel opinion, licence, broker approval) with `evidence_hash`, and `signature` over the canonical form of all these fields by a key the approver controls. A record is valid only if its signature verifies, it is inside its validity window, it is not revoked, and its tenant, broker, user class and mode match the order, and its `capability_ids` include the capability (strategy or tool) that produced the order. An order needs a valid record for every gate that applies, and a record can be revoked at any time (revocation halts unsent orders). Required tests: wrong tenant, wrong broker, wrong user class, wrong mode, expired, revoked, tampered signature, missing second gate. The feature flag has no effect without a current record ([ADR-006](../decisions/ADR-006-engineering-scope-vs-activation.md)).

## 6. Jobs and memory

`Job` ([ADR-002](../decisions/ADR-002-durable-jobs.md)): `job_id`, `tenant`, `kind`, `schedule`, `budget` (tokens, money, calls), `idempotency_key` per external effect, `state`, `app_version`, `history`.

`MemoryItem`: `tenant`, `scope`, `kind` (thesis, note, journal, preference), `content`, `instrument_ids`, `market`, `source_run_id`, `created_at`, `supersedes`. The upstream thesis store is imported into this shape; its fields lack tenant, market, ISIN and currency.

## 7. Versioning rules

Schemas carry `schema_version`. A payload change that removes or renames a field is a new major version with a migration; additive changes are minor. Stored results are never rewritten; they are re-read through a converter.
