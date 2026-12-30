# ADR-009: Self-improvement with protected parts and unseen-case gates

Status: proposed, waiting for approval of [the full plan](../../Plan/Full-Plan.md) (founder direction, 2026-12-20). Recorded by Claude Code.

## Decision

1. Port the core of [Harness²](https://github.com/google-research/harness2) (Apache-2.0) with its licence notice, and write a Finbuzz adapter for its executor interface (`surface`, `materialise`, `execute`, `read_trajectory`, `preflight`). Read at commit state of 2026-11-02; pin the exact commit when porting.
2. The editable surface lists what may change. Safety rules, risk limits, formulas, number checks, approvals, the exam and the improver's own gate are not in it, so a change to them is invalid input.
3. Three levels: automatic for low-risk wording and retrieval settings, founder approval for anything consequential, never for protected parts. A part that a financial decision uses always needs approval, including its trial.
4. One try is a filter. Promotion needs repeated paired runs. A change needs a gain on unseen cases larger than run-to-run variation, or equal quality with at least 15% fewer tokens, and no critical regression.
5. Finance checks (totals, citations, limits) guide the choice between candidates. Tested code and tools have no internet; only the model gateway reaches a provider, and exam answers are stored out of reach.
6. Static, reflection, Harness² and full-loop versions are compared over several cycles. If the full loop does not win, the simpler version stays.

7. A small cycle at both levels runs from part 2, on Gym tasks from part 6, and in full from part 7.

## Disagreement on record

Codex's review (2026-12-20) advised rejecting Harness² for live use, because it edits without a verifier, and constraining the loop with RRSI and AHE. The founder decided Harness² is core. Resolution: adopted, with experiments separated from live answers, verifiers added, and RRSI and AHE rules on top.

## Evidence

- Harness² reports up to 11.5 points on WorkBuddy-Bench ([2610.14224](https://arxiv.org/abs/2610.14224)). One step needs 4 task runs and 3 improvement sessions (`harness2/core/recursion.py`).
- Gains from improving the improver fluctuated and did not accumulate in web-search agents ([2612.14010](https://arxiv.org/abs/2612.14010)).
- ACE without labelled answers: +11.0 on Formula, -3.4 on FiNER. With gpt-oss-120b writing the lessons, FiNER rose 5.9 points against 7.6 with the stronger model ([2510.04618](https://arxiv.org/abs/2510.04618), tables 2 and 16).
- The Harness² guide reports a run in which the agent downloaded its task's rubric.

## Not verified

Any gain on Indian finance or on Groq's models. Claude plan capacity for about 108 sessions a cycle.
