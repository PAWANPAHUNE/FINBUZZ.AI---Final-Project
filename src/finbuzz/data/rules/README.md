# The rule book

Each `*.yaml` file here is one list. An entry is one value for one period.

```yaml
- name: stt.delivery.buy        # lower-case parts split by dots
  value: 0.1                    # number, yes/no, text, or a list (tax bands)
  unit: percent of value        # what the number counts
  from: 2004-10-01              # first day; null = in force when checked, start not known
  to: null                      # last day; null = still in force as far as we know
  source: https://...           # the official page
  verified: true                # someone read this value on that official page
  checked: 2026-12-24           # the day it was looked up
  note: ""                      # what a reader must know, in plain words
  not_used: ""                  # only when no code reads it: why, and what does the work instead
```

Read it with `finbuzz.data.rulebook.value(name, on=day)`, or inside a capability with
`ctx.data.rule(name, on=day)`, which also records the source. Both give a `Rule` with `.value`,
`.unit`, `.link` and `.verified`. A result that uses a rule with `verified: false` must say so.

- When a value changes, close the old entry (`to:`) and add a new one. Never overwrite it.
- Two entries of one name may not cover the same day. A day without an entry is a gap, not a guess.
- Percentages are percent: 0.1 means 0.1%, not 10%.
- `tests/app/test_rules_used.py` looks for the code that reads each rule. A rule that no code reads
  says so in `not_used` of its newest entry, or somebody corrects it one day and nothing changes.
