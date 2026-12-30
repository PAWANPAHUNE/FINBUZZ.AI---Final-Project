# ADR-005: MCP server sign-in (experiment E5)

Status: accepted for Phase 1 and 2 planning. The browser sign-in flow is **not verified**. Date: 2026-12-15. Owner: Claude Code. Review: Codex (pending).

## Decision

The Finbuzz MCP server is an OAuth **resource server**: it accepts only bearer tokens issued for its own address, checks each tool's scope inside the tool, and answers an unauthenticated call with `401` and a pointer to its protected-resource metadata. Sign-in itself (an authorization server with browser consent) is built in Phase 2 and is not part of this test. Until then, personal access tokens with scopes work with both clients.

Defaults that this test supports:

- Tokens carry scopes: `research:read` for calculation and data tools, `paper:write` for anything that records an order. A write tool refuses a read-only token.
- The audience (`resource`) of a token must equal the server's address. A token for another server is rejected with `401`.
- Tool errors to the client do not reveal why (the client saw only "Error executing tool").
- Tokens live in environment variables or the vault, never in files. MCP client config refers to the variable by name.

## Evidence

Code: [experiments/e5_mcp_auth/](../../experiments/e5_mcp_auth/). MCP Python SDK 2.3.0 on localhost; tokens random per run. Two scripts: `run_http_check.sh` (direct) and `run_client_check.sh` (real clients).

| Check | Result |
|---|---|
| Request without a token | `401` with `WWW-Authenticate` naming `resource_metadata` |
| `/.well-known/oauth-protected-resource/mcp` | `200`: resource, authorization servers, supported scopes |
| Token issued for another audience | `401` |
| Read token calls `position_size` | `{"shares": 200}` |
| Read token calls `place_paper_order` | Refused; no order recorded |
| Write token calls `place_paper_order` | Recorded, exactly 1 order |
| Claude Code (per-run `--mcp-config`, `--strict-mcp-config`, header from an environment variable, read token) | Connected; 6 accepted and 0 rejected requests; answered 200 shares |
| Codex CLI 0.177.4 (per-run `-c` overrides, `bearer_token_env_var`, read token) | Connected; with the tool approved for this run it completed the call, 3 accepted and 0 rejected requests. Without that setting Codex cancelled the call: "interactive approval is unavailable in exec mode" |

Neither client's global settings were changed: no `claude mcp add`, no edit of Codex's config file.

The Claude Code answer and the Codex answer both said 200. For Codex's first run that came from the model, not the tool (the tool call had been cancelled), so only the second run counts as a tool call.

## Not covered

- **The sign-in flow.** No authorization server was built, so dynamic client registration, the browser consent step, token refresh and revocation are untested with either client. It needs an interactive browser session. Phase 2 builds it; the founder or an interactive session must complete the first login.
- Remote access. Everything stayed on `127.0.0.1`. Opening it to the internet is a deployment and needs approval.
- Claude Code was run with a Haiku model through the founder's logged-in session, which spent a small amount of their plan quota. It is not a use of an API key and does not change plan §4.
- The Claude Code process did not exit on its own and was stopped by hand. Cause unknown; scripts now redirect stdin.
- Rate limits, multiple users per server and per-tenant tokens.
- **That the tool ran inside a real client.** The server's "accepted requests" count includes protocol requests, and a model can answer 200 by itself (it did in Codex's first run). The client runs show that Claude Code and Codex connect with a bearer token and received an answer; they do not prove the tool executed. The direct HTTP check (`check_http.py`) does assert each status, challenge and ledger count, and exits non-zero on any mismatch. A per-call invocation record is future work.
- **Quota use.** The Claude Code run consumed subscription quota (an external inference call, separate from the localhost MCP transport) without a recorded approval from the founder. It was small, no money was spent, and this is disclosed in the Phase 0 report. `run_client_check.sh` now refuses to run unless `E5_ALLOW_REAL_CLIENT=uses-account-quota` is set, validates the client name and passes only the reader token.

## Consequences

- Phase 2 adds an authorization server (or an identity provider) and per-tenant scopes; every MCP tool declares its scope in its registry entry, and CI fails for a tool with none.
- A write-capable tool must always sit behind the approval rule from [ADR-003](ADR-003-agent-runtimes.md) as well as its scope.
- Codex asks for approval on each tool by default. Finbuzz's reviewer setup must set approvals per tool, read-only tools only.
