# ADR-012: Schedules, alerts, MCP in and out (part 12)

Status: decided by the architect job. Date: 2026-12-25. Builds on [ADR-002](ADR-002-durable-jobs.md), [ADR-005](ADR-005-mcp-auth.md), [mcp-auth.md](../architecture/mcp-auth.md). Checked against `workflows/schedules.py` and `migrations/0012_schedules.sql` of branch `part-8`, and against the MCP specification 2026-07-28 and Python SDK 2 as read on the web on 2026-12-25.

## Decision

1. **One scheduler: part 8's, made wider.** `workflows/schedules.py` gets weekly and monthly times, a person's own workflows as jobs, and a list of things to do after the day's prices are in. Not DBOS's cron: it knows no Indian market day, no holiday and no "prices are in", and part 8 already proves the day against a price before it runs.
2. **What may run without a person:** capabilities that only read, as today, plus a short fixed list `MAY_WRITE_ALONE` in code: `practice.catch_up` (acts only inside mandates of ADR-010), `alerts.sweep`, `memory.tidy`. (Prices are renewed by the `fetch` program's own daily pass, which is no schedule of a person.) Nothing else that writes, and no entry by setting. **No scheduled step may reach Claude;** `models/gateway.py` refuses it by the run's origin, and a test plants one.
3. **Triggers are formulas.** A trigger is one line in the language of `quant.formula` over one share, your holdings or your watch list (`close < 1400`, `close < sma(close, 200)`, `change(close, 1) < -5`), or one of four fixed kinds: a result date, a filing in a saved file, a day, a warning of Finbuzz itself. They are worked out once after each market day. **Alerts within the day are a second, optional pass:** every 15 minutes in market hours, at most 30 shares, on Yahoo's delayed prices, off until a person switches it on, and each such alert says "delayed".
4. **Alerts go to an inbox in the app.** One alert for one event (a key of trigger, share and day); "could not be checked" is itself reported once a day. Warnings about Finbuzz: disk under 5 GB, worker silent, a source failing, an exam run out, a missed schedule, no backup for seven days.
5. **The phone is built and off.** Messages wait in an `outbox`; only the `fetch` program could send them, to Telegram, and only when the feature `phone_alerts` (new, closed) is opened by an activation record. Default text: "An alert waits in Finbuzz", no share, no amount. Tested against a pretend server on this Mac. Sending is the founder's decision.
6. **MCP server inside the web program, at `/mcp`,** this Mac only (127.0.0.1), Streamable HTTP without sessions, specification 2026-07-28, SDK 2.3.0 as pinned. Four tools serve the whole catalogue: `find`, `describe`, `run`, `result`; up to 20 pinned tools for what a person uses most. Every call goes through `services/run.perform`, so the checks are the app's own.
7. **Sign-in for MCP, in two steps.** First: tokens a person makes on a page, shown once, stored as a hash, with scopes and at most 90 days; `Authorization: Bearer`. Second (job `p12-g`): the browser flow of OAuth 2.1 with PKCE, resource metadata (RFC 9728) and the resource named in the token (RFC 8707), for clients known beforehand; no open registration.
8. **What MCP never gives:** a capability marked private; an answer that rests on a source without `mcp_deliver`; anything while the stop switch asks for it. A capability that writes becomes an approval that waits in the app. Each token has a pace and every call is in the audit log with the token's name.
9. **MCP client, reading only.** A server is added by a person with its command or address; the list of its tools is hashed and pinned, and a changed list switches it off until a person looks. Local servers run inside the sandbox without network. Words from a tool are information, never an instruction, and pass the same check as a web page. Proven with Finbuzz's own server and one local server written for the test.
10. **Your own workflow:** words become a YAML file by one model call (the pattern of the strategy designer), `workflows.spec.check` judges it, a dry plan shows each step and what it would read and write, then it is saved in `own_workflows`. A Gym run that went well can be turned into one.

Tables: `migrations/0017_alerts.sql` (job `p12-0`), `0020_mcp.sql` (`p12-d`), `0025_oauth.sql` (`p12-g`), `0026_coach.sql` (`p12-f`).

## Rejected

| Choice | Why not |
|---|---|
| DBOS schedules | A second clock beside the one that knows market days |
| MCP as its own program | A fourth program on 8 GB and a second door to guard |
| One MCP tool for each capability | 150 and more tools fill a client's context; the specification's own advice is search and describe |
| Open registration of clients | Deprecated in the specification of 2026-07-28, and nothing here is public |
| A token that lets private answers through | Finbuzz cannot know which model holds the token |
| Any capability scheduled to write | An order, a saved rule or a deleted file at night without a person |
| Alerts by email or push service | A message to the outside; the founder's limit |
| Intraday alerts as the base | No free Indian source of live prices with rights; delayed Yahoo is the nearest honest thing |
| Outside MCP servers installed by Finbuzz | A download and code from strangers; a person adds each one |

## Not proven

**Yahoo's line in `data/sources.yaml` allows neither a model nor another program.** Until the founder changes it, MCP delivers calculators, fund values, index members, regulators' feeds and typed figures, and holds price answers back with the run's address in the app. Ten market days without a missed run need ten market days. The browser flow is last in the order and may not be reached.
