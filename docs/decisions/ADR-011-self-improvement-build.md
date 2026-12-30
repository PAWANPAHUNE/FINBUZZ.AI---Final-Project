# ADR-011: Self-improvement, all methods and one gate (part 7)

Status: decided by the architect job. Date: 2026-12-25. Builds on [ADR-009](ADR-009-self-improvement.md). Checked against `src/finbuzz/improve/` of `build-all` at `997c627`: today one cycle changes two notice prompts and adopts the winner without asking.

## Decision

1. **One list of everything that may change: `improve/surface.py`.** Each entry is a `Surface(key, kind, level, exam, critical)`. Three levels:
   - `alone`: adopted after the gate, with undo. Wording of prompts for work that is not critical, lessons of the playbook, search settings inside fixed bounds (`memory.search` weights, number of results, context share).
   - `ask`: a person says yes on the Improve page before anything is used. Prompts of critical work (figures, orders, tax, risk), role files, skill texts, workflow files, the choice of model for a kind of work, the improver's own prompts.
   - `never`: the gate, exam cases and pass marks, `core/policy.py`, source rights, the network list, risk rules and the stop switch, every formula in `finance/` and `quant/`, the sandbox profile, the surface list itself. A proposal that names one is refused in code and counted.
   Finbuzz never changes Python code while it runs. A finding that needs code becomes a written proposal for the builder.
2. **Six roles, one guard.** Collector, diagnoser, proposer, tester, gate, keeper. Only the tester reads unseen cases. `improve/sealed.py` builds what each role may see, and every unseen case carries a marker string: a model request of the diagnoser or proposer that holds a marker is refused before it leaves, and a test plants one. The gate and the keeper are code without a model.
3. **Five methods behind one form,** `Method.propose(evidence) -> list[Change]`:
   - `harness2`: today's cycle, for any surface.
   - `rrsi`: the smallest change that could help, and in every cycle one removal; a removal stays when the score does not fall on fresh cases.
   - `ahe`: every proposal states beforehand which cases will turn. After the test the forecast is scored. A method whose forecasts are no better than chance over ten proposals loses its turn until a person gives it back.
   - `self_harness`: failures grouped by keys the code already has (kind of work, model, the check that failed, the tool, the source). No model sorts them.
   - `ace`: the playbook. One lesson is one line with counts of helped and harmed; each new line is tested alone; a line that harms is taken out.
4. **The gate stays `improve/gate.decide` and gets three sets:** cases the proposer sees, cases for the gate, unseen cases looked at once for each change (the look is recorded). No critical case may get worse, cost may not rise, and the gain must beat chance. Then a **trial**: the change serves one run in five (by the run's id, so a replay gives the same) for seven days or thirty runs, watched by the checks of point 6. One critical failure takes it back at once. With one person this is a tripwire, not a measurement, and the page says so.
5. **Refused changes are remembered.** Before a proposal is shown, its digest and its nearness to refused ones (the search model already here, 0.9 and above) are checked; a repeat is dropped unless new failures are named.
6. **Checks of real runs.** Every finished run gets marks by code: figures checked, form fitted, refused or not, sources named, time, cost. One run in ten of work that is not private is judged again by Groq for wording only. The **judge** never scores a figure and counts only after it agrees with at least 26 of 30 answers the founder marked; until then "not proven" stands on the page.
7. **Budgets.** The improver uses Groq, the queue `background`, at most 40 requests a day for each model, and gives way when a person's run waits. Claude only when a person presses "improve this with Claude"; that is the person's ask and is counted as such.
8. **The improver is improved the same way,** against twelve planted faults whose repair is known. Its prompts are `ask`; its gate is `never`.
9. **Four-way test, small:** old or new harness with old or new model, 20 cases each, so that a gain is not given to the wrong cause.
10. **Memory:** `working` notes live as long as their run; `improvement` holds lessons, refused changes and results of trials. A finished run leaves a note made by code (asked, used, ended how), with the privacy of what it read.
11. **The same calculation again:** `calc_cache` by capability, digest of the input, day of the data and version of the code, for capabilities that read only, use no model and are not private. The answer says when it was worked out. **Nearness cache: a trial** on definitions and help only, at 0.95; kept only if fifty checked hits hold no wrong one.

Tables: `migrations/0016_improve.sql`, written by job `p7-0`.

## Rejected

| Choice | Why not |
|---|---|
| A database role for each improver role | Six roles, each with grants on every table: weeks of work for a guard the marker test gives in a day |
| Searching prompts by hundreds of variants (DSPy, GEPA) | Groq's free plan gives 100 requests a day for each model |
| Changing code at run time | A fault there removes the guards themselves |
| A model sorts failures | It finds groups that are not there and costs requests; the keys are already in the tables |
| Model as judge of figures | Figures are checked by code |
| Adopting critical prompts alone | A wrong tax or order sentence costs money |
| A trial on half of the runs | One person: a bad change would meet half of their day |
| Fine-tuning | No free way on this Mac; `tech-stack.yaml` says later |

## Not proven

The trial cannot show a small gain with one person. The judge waits for 30 marks. Organisation and workflow levels are written as surfaces but only prompts, lessons, search settings and skill texts have exams today; a surface without an exam can only be `ask`.
