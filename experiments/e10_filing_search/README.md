# E10: can the search in filings be made better?

Run on 2026-12-25 on the founder's Mac. **All filings are made up.** No real filing is saved yet, so
nothing here says how well Finbuzz searches a real annual report of 300 pages. No model service was
called.

## The test

`cases.py`, written before any search was run on it: 90 pages of five companies in two years, 30
questions, one right page each. The same section of another company or year has nearly the same
words. Ten questions use the words of the page, ten use other words, ten are in Hindi written in
Latin letters or name no company.

`found.json` holds what the search of Finbuzz gave for them, in a real database, with the word model
that Finbuzz uses.

## A second look (reranking) and more ways of asking (query rewriting)

| Way | Right page first | Among the first five | Time for one question |
|---|---|---|---|
| Finbuzz today: words and meaning together | 23 of 30 | 29 of 30 | 0.02 s |
| Words alone | 13 | 13 | |
| Meaning alone | 22 | 29 | |
| Second look at the first 20, `Xenova/ms-marco-MiniLM-L-6-v2`, with the title | 25 | 30 | middle 0.67 s, slowest 1.23 s |
| The same without the title | 24 | 29 | slowest 0.80 s |
| `jinaai/jina-reranker-v1-tiny-en`, with the title | 18 | 28 | slowest 0.54 s |
| Meaning alone in this trial's own index | 19 | 29 | |
| The same, question rewritten by code | 23 | 30 | |
| The same, both questions joined | 17 | 30 | |

**Neither is kept.** The best of each finds one page more among the first five, which is one
question in thirty and can be chance. The second look would add a model of 80 MB to a Mac with 8 GB
of memory. The word list of the rewriting was written after the questions, so its result is too
good. A model could rewrite questions better than a word list; no key was set, so that was not
tried.

**What would decide it:** 30 questions to real filings that the founder has saved. If today's search
finds clearly fewer than 29 of 30 there, run `rerank.py` again first: it puts the most right pages
at the top and stays under the three seconds that were asked for.

## Following links (Graph RAG): which companies share a promoter?

The test set (`tests/app/promoter_cases.py`) was committed before the code: 14 questions, 16 right
companies.

| Way | Right companies | Wrong companies | Questions with exactly the right answer |
|---|---|---|---|
| `research.same_promoter`, which compares the names in the promoter tables | 16 of 16 | 0 | 14 of 14 |
| Search, first five passages | 7 | 4 | 6 |
| Search with the links of memory | 7 | 5 | 5 |

**Kept**, because a search can only return passages, and the answer is a comparison of all of them.

## Not tried

iXBRL, the format in which figures of a filing carry their own names: it needs a file that the
founder has saved, and there is none.
