# ADR-003: Agent runtimes (experiment E3)

Status: accepted for Phase 1, mocked evidence only. Date: 2026-12-15. Owner: Claude Code. Review: Codex (pending).

Proposed change: [ADR-007](ADR-007-hybrid-models-and-engines.md) would allow the founder's own plan sign-in for personal sessions they start themselves.

## Decision

Keep the plan's split, now backed by a test:

- **LangGraph agent loop** (`langchain.agents.create_agent` plus `HumanInTheLoopMiddleware`, LangGraph 1.3.3, LangChain 1.6.0) is the default runtime for tool use, multi-step work and approvals.
- **Deep Agents 0.7.49** is an adapter for long research with planning. It takes the same tools, checkpointer and approval setting, so adding it costs one function (`build()` in [run.py](../../experiments/e3_agent_runtimes/run.py)).
- **Claude Agent SDK 0.2.193** is an optional adapter, enabled only with an approved API key. It is Claude-only and starts a local program, so it runs in a sandboxed worker.
- Calculations, risk checks and order logic stay as plain code. The agents only call them.

## Evidence

Code: [experiments/e3_agent_runtimes/](../../experiments/e3_agent_runtimes/). Run with `check.sh`: every phase is a separate process inside a macOS sandbox that denies all network access, with LangSmith tracing turned off. A probe inside the sandbox confirmed outside connections fail.

**All of this used a scripted fake model. It shows how the runtimes behave, not how well any model chooses tools.** Nothing here is verified against a real model.

| Check | LangGraph | Deep Agents |
|---|---|---|
| Model calls a tool; tool result returns to the model | Pass: `position_size` returned 200 shares, ₹10,000 at risk (expected 1,000,000 × 1% ÷ 50 = 200) | Pass, same result |
| Run stops before a side-effect tool | Pass: stopped for approval with no order recorded | Pass |
| Resume in a **new process** from a saved checkpoint (SQLite), with a model that lost its place | Pass | Pass |
| Approve | 1 order recorded | 1 order recorded |
| Reject | 0 orders recorded; the run continued with the rejection | 0 orders recorded |
| No network needed | Pass | Pass |

The Claude Agent SDK was not run. [check_claude_sdk.py](../../experiments/e3_agent_runtimes/check_claude_sdk.py) builds its options and confirms an in-process tool server, a per-call permission callback, a pre-tool hook, and turn and budget caps all exist. A live run is blocked until an API key is approved (plan §4: a personal subscription cannot power the backend).

## Re-run with an input-driven model (2026-12-15, after the Codex review)

The scripted model of the first run ordered 200 shares whatever the sizing tool returned. It is replaced by a model that reads the account, risk, entry and stop from the user message, ordering exactly the shares the sizing tool returned, with no state of its own. `check_e3.py` runs three different inputs on both runtimes and asserts that the run stops for approval, the pending order carries the sized shares, the ledger is empty before the decision, and the ledger holds exactly that order after approval and nothing after rejection. 60 assertions passed; the script exits non-zero on any failure, and aborts if the sandbox network probe does not fail. This still tests the approval mechanism, not a real model's behaviour.

## Not covered

- Real tool-choice quality, citations, number accuracy and prompt-injection resistance. These need a real model and move to Phase 2 with recorded responses, then live checks once a key is approved.
- Streaming, parallel tool calls, sub-agents, long-context behaviour and cost.
- What telemetry each library would send if the network were open. Blocking the network and turning tracing off is the default setting for every worker.
- Memory and speed. Not measured.

## Consequences

- The approval rule lives in one place: a tool name set passed to the runtime. Phase 6 and 7 add the order tools to it, and a test must prove each live-capable tool is on the list.
- Checkpoints are the agent's conversation state only. Schedules and retries stay with the jobs engine ([ADR-002](ADR-002-durable-jobs.md)).
- A dependency added later for Deep Agents or the Claude SDK must not change the default build's network behaviour.
