# Skill audit records

One YAML file per reviewer group. Each skill has one record, written after reading its source at commit `314ee8b3`. The audit tool merges these into `docs/coverage/capabilities.json` and `docs/research/india-parity.md`, and fails if a skill is missing or a field is empty.

| Field | Meaning |
|---|---|
| `id` | Canonical skill ID |
| `purpose` | What the code does, in one sentence |
| `entrypoints` | Runnable scripts with their main arguments |
| `engine` | `deterministic`, `llm`, `vision` or `mixed`. What does the core work |
| `data_needs` | List from: eod_prices, intraday, quotes, fundamentals, estimates, earnings_calendar, corporate_actions, dividends, index_constituents, sector_taxonomy, ownership, futures_positioning, options, macro, news_search, filings, breadth_csv, crypto, chart_image, user_input, upstream_artifacts, none |
| `network` | Hosts the code calls, or `[]` |
| `env_vars` | Variables read, or `[]` |
| `side_effects` | Files written, subprocesses, browser use, state changes |
| `outputs` | Artifacts and formats |
| `depends_on` | Other skill IDs whose output it needs or can use |
| `us_assumptions` | Hard-coded US facts with `path:line` |
| `india_method` | What changes for India, and what must stay the same |
| `india_status` | `adaptable`, `equivalent_needed`, `proxy_only`, `not_applicable` or `market_neutral` |
| `india_data` | Data and fields needed for India |
| `india_tests` | Two to four specific tests with expected behaviour |
| `policy_class` | Highest output class: `data`, `calculation`, `commentary` or `security_opinion` |
| `surface` | `tool`, `agent_skill`, `workflow_step` or `internal` |
| `integration` | `wrap_as_is`, `wrap_with_adapter`, `overlay_needed` or `reimplement` |
| `difficulty` | 1 easy to 5 hard |
| `blockers` | Objects with `reason` and `unblock`, or `[]` |
| `notes` | Defects, doc-versus-code differences, anything surprising, with `path:line` |
