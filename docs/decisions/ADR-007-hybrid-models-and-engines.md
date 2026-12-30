# ADR-007: Hybrid models, and one owner for each kind of agent work

Status: proposed, waiting for approval of [the full plan](../../Plan/Full-Plan.md) (founder direction, 2026-12-20). Replaces the API-key requirement of [ADR-003](ADR-003-agent-runtimes.md) and B-17 for founder-started personal sessions only; it stays for other users, hosting and unattended jobs. Recorded by Claude Code.

## Decision

1. Python calculates. Groq does routine language work. Claude, through the Claude Agent SDK on the founder's plan, does planning, critical analysis and self-improvement.
2. A table maps eight task classes to a first choice and normally one backup. A model enters a class only by passing its exam. Privacy, permission and exam result are checked first and can only block.
3. Critical classes have no weaker backup. When Claude is unavailable, progress is saved and the task pauses.
4. LangGraph owns workflows with known steps. The Gym has two engines behind one interface: Claude Agent SDK (main) and Deep Agents (second). One planner per task.
5. LiteLLM is used as a library behind Finbuzz's own checks, never as the authority on what is allowed.
6. A Claude run starts only with a confirmed plan sign-in, no API key in its environment, and usage credits turned off. If billing cannot be confirmed, it is refused.
7. The pass marks for each class are in [the full plan](../../Plan/Full-Plan.md), section 7, and apply to backups too.

## Evidence

- A Deep Agent with all 81 upstream skills needs 12,733 tokens for its first request ([E6](../../experiments/e6_context_budget/README.md)); Groq lists 8,000 tokens a minute per model and counts limits per organisation ([source](https://console.groq.com/docs/rate-limits.md)).
- Many routing methods perform alike and some do not beat a simple baseline ([2601.07206](https://arxiv.org/abs/2601.07206)); chains of more than two models did not help in 118 of 135 comparisons ([2605.06350](https://arxiv.org/abs/2605.06350)).
- The Agent SDK draws on plan limits when signed in with a plan ([article](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan)). Products for others must use API keys ([rules](https://code.claude.com/docs/en/legal-and-compliance.md)).

## Alternatives

| Option | Why not |
|---|---|
| Groq only | About 28 full requests a day per model; long tasks do not fit |
| Deep Agents as the only harness | Needs an API model to run at full size; costs money |
| Claude only | Uses up the plan on routine work |
| Learned router now | No data of our own yet |

## Not verified

The founder's real Groq limits, how far a $20 plan goes, and unattended use of the plan (off by default).
