# MCP server and sign-in

Status: proposed for Phase 2; Codex review pending. Evidence so far: [ADR-005](../decisions/ADR-005-mcp-auth.md) (bearer tokens and scopes tested with Claude Code and Codex on localhost; browser sign-in **not** tested). Spec baseline: MCP specification 2026-07-28 ([Plan §3](../../Plan/Plan.md)); re-read the authorization and transport sections before building Phase 2.

## 1. Principle

The MCP server is another front end to the shared API, not a second system. Every tool is generated from the capability registry and carries the same scope, output policy gate and activation gate as the web app. A tool without a declared scope fails CI.

## 2. Identities and tokens

| Token type | Who | Lifetime | Phase |
|---|---|---|---|
| Personal access token (scoped, revocable) | Developer connecting Claude Code or Codex | Up to 90 days; shown once; stored hashed | Phase 1 to 2 (tested in E5) |
| OAuth access token (authorization code with PKCE, issued by Finbuzz) | Any MCP client that supports sign-in | Short (minutes); refresh tokens rotate | Phase 2 |
| Service token | Our own workers calling the API | Per job, tenant-bound, minutes | Phase 1 |
| Provider keys of the user (BYOK) | Not tokens for us: stored encrypted, used by workers on the user's behalf | Until revoked | Phase 2 |

Sign-in with Google identifies the person only; no mailbox access is requested ([spec §9](../../FINBUZZ_MASTER_BUILD_SPEC.md)). Passwords are not stored by Finbuzz.

Every token is bound to a tenant, a user, an audience (the server's address; tokens for another audience get `401`, tested) and a scope list.

## 3. Scopes

| Scope | Allows | Notes |
|---|---|---|
| `research:read` | Data, calculations, screens, reports, retrieval | Default for personal tokens |
| `memory:read`, `memory:write` | Notes, theses, journal | Own tenant only |
| `portfolio:read` | Holdings and positions the user supplied or connected read-only | |
| `automation:manage` | Create, pause, resume, cancel jobs within a budget | Budget cap in the token |
| `strategy:write` | Save strategy specs | |
| `paper:write` | Record paper orders | Tested: a read token is refused |
| `trade:propose` | Create an order for approval | Never executes |
| `trade:execute` | Submit an approved order | Needs an activation record and a signed approval ([ADR-006](../decisions/ADR-006-engineering-scope-vs-activation.md)); disabled in the default build |
| `admin:keys` | Manage BYOK keys | Never offered to MCP clients |

A scope is necessary, not sufficient: write tools also pass the approval rule from [ADR-003](../decisions/ADR-003-agent-runtimes.md), and restricted tools need their activation gate.

## 4. Request handling

1. Reject without a valid token: `401` with `WWW-Authenticate` pointing to the protected-resource metadata (tested).
2. Check audience, expiry, tenant status, scope.
3. Look up the tool in the registry; check its activation gate and market.
4. Apply the rate limit and cost budget for the token.
5. Run the capability; wrap in the result envelope ([data-contracts.md](data-contracts.md) §1); apply the output policy gate.
6. Write an audit record: token id (never the token), tool, arguments hash, result status, data sources, cost.

Error messages to clients never say which check failed beyond the standard codes (tested: the write refusal revealed only "Error executing tool").

## 5. Transport safety

- Local and development servers bind to `127.0.0.1` only. A hosted server sits behind TLS.
- Validate the `Origin` and `Host` headers on the streamable HTTP endpoint to prevent browser-based rebinding attacks, as the transport guidance requires. Not yet tested here; add a test in Phase 2.
- No tokens in query strings or logs. Client config refers to a token by environment-variable name.
- Response size and time limits per call; long work returns a job id and is read back through a result tool, so a disconnect does not lose the work ([ADR-002](../decisions/ADR-002-durable-jobs.md)).

## 6. Client connection

| Client | Method | Verified |
|---|---|---|
| Claude Code | Per-run `--mcp-config` file with an HTTP server and an `Authorization` header read from an environment variable | Yes, with a bearer token (E5) |
| Codex CLI | `-c mcp_servers.<name>.url`, `bearer_token_env_var`, and per-tool `approval_mode`; Codex cancels unapproved tool calls in non-interactive mode | Yes, with a bearer token (E5) |
| Both, OAuth sign-in in a browser | Authorization server, consent page, dynamic client registration, refresh and revoke | **No.** Needs an authorization server and an interactive session |
| Claude.ai and other hosted clients | Custom connector with OAuth | No |

## 7. What is built when

| Phase | Deliverable |
|---|---|
| 1 | Token model, hashing, scopes, audit log, tool registry with scope check, personal access tokens |
| 2 | Remote server, authorization server or identity provider, Google sign-in, consent screen, refresh and revoke, Origin and Host checks, client compatibility tests for Claude Code and Codex including the browser flow (first login done in an interactive session) |
| 3 | One MCP tool per capability and web parity test ([web-ia.md](web-ia.md)) |
| 7 | `trade:*` scopes wired to the disabled live adapters, with activation records |

## 8. Open questions

- Whether delivery of licensed data through MCP counts as a separate medium or redistribution under NSE and BSE terms (Q-1, [lawyer briefing](../../founder-track/lawyer-briefing.md)). Until answered, MCP responses need `mcp_deliver` and `external_ai` on every source ([data-contracts.md](data-contracts.md) §2), which default to false, so a licensed value is not returned through MCP, even to its owner, without a recorded right. `display_others` data is blocked as before.
- Whether an enterprise team plan needs a customer's own identity provider; not planned yet.
