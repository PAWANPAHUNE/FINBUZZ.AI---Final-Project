# E6: how large is a Deep Agent's first request?

Run on 2026-12-20, offline, with a fake model. Token counter: tiktoken `o200k_base`, so counts for Groq and Claude models will differ somewhat.

```bash
uv run --no-project --python 3.12 --with deepagents==0.7.53 --with tiktoken \
  python experiments/e6_context_budget/measure.py "$PWD/upstream/claude-trading-skills"
```

| Set-up | Prompt | Tool descriptions | Total |
|---|---:|---:|---:|
| No skills | 4 | 2,515 | 2,519 |
| All 81 upstream skills | 10,218 | 2,515 | 12,733 |

**Meaning:** Groq's page lists 8,000 tokens a minute for each model, so the second set-up cannot send its first request. Skills must be searched, not listed. See [ADR-007](../../docs/decisions/ADR-007-hybrid-models-and-engines.md).

**Not covered:** a real Groq call, a trimmed tool set, and later requests in a run, which are larger.
