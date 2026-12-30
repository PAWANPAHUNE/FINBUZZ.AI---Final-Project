# E7: what does the harness add to a plain model call?

Run once on 2026-12-24 with real Groq calls on the free plan. Ten sums in rupees were each asked twice at the same moment: as one plain call to `openai/gpt-oss-120b`, and as a question in Finbuzz (calculator, number check, correction). The right answers come from code in `compare.py`. An answer is right when the right figure is in it.

**Only sums 1 to 8 are compared.** Groq's free allowance for the day ran out during sum 9, so Finbuzz moved to its backup, Claude Sonnet, for part of 9 and all of 10.

| Sum | Right figure | Plain call | Finbuzz |
|---|---:|---|---|
| 1. Profit on 137 shares | 18,173.05 | right | right |
| 2. Yearly growth over 4 years | 13.16 | wrong | right |
| 3. Monthly investing, paid at the start of the month | 2,255,224.97 | wrong | wrong |
| 4. Loan payment | 26,029.88 | wrong | right |
| 5. Average price of two buys | 599.03 | right | right |
| 6. Whole shares for a 0.75% risk | 149.00 | right | right |
| 7. Dividend yield | 0.77 | right | right |
| 8. Price rise over 17 years | 152,566.53 | wrong | right |
| **Right** | | **4 of 8** | **7 of 8** |

| Average for each sum | Plain call | Finbuzz |
|---|---:|---:|
| Tokens | 383 | 1,881 |

**Meaning**

- The plain model slips in long multiplications and powers. Its four misses were small, about 0.1% or less of the right figure. Two were stated without saying they were rounded or approximate.
- Finbuzz's miss was the larger one, 0.9% too low. The arithmetic was exact, but the model used the formula for paying at the end of each month although the question said the start. A calculator cannot catch that, so monthly investing and loan payments need fixed formula tools.
- The gain costs about five times the tokens and, on the free plan, waiting: from the sixth sum on, Groq's limit for each minute stretched answers to between 10 and 30 seconds.
- For sums 9 and 10 the backup gave the right answers. That shows the fallback works; it says nothing about the harness against a plain call.

**Limits:** eight sums, one try each, one model. This model had failed the "explain" exam shortly before, so its marks were cleared in the scratch copy to let it answer. Answers and token counts are in [results-2026-12-24.json](results-2026-12-24.json).

```bash
PYTHONPATH=src uv run python experiments/e7_harness_value/compare.py results.json   # Finbuzz must be running
```
