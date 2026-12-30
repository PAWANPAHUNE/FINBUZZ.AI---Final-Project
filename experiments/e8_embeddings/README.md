# E8: which small model reads the notes, and how good the whole search is

Run on 2026-12-24 on the founder's Mac (8 GB). The 60 passages and 55 questions in
`src/finbuzz/memory/cases/search.json` are made up, in English, Hindi and Hindi in Latin letters.
The right answers were fixed before the first run. The set is small, so a difference of one or two
questions proves nothing.

## 1. Meaning only, four model files

`python experiments/e8_embeddings/measure.py FOLDER` writes `results.json`. 43 questions have an answer.

| Model | First | In first 5 | Mean 1/place | Load | One text | Peak memory |
|---|---|---|---|---|---|---|
| MiniLM-L12 multilingual, full size | 28 | 36 | 0.721 | 1.3 s | 20 ms | 627 MB |
| bge-small-en-v1.5 | 18 | 28 | 0.519 | 0.5 s | 15 ms | 249 MB |
| multilingual-e5-small, 8-bit | 26 | 34 | 0.698 | 0.7 s | 9 ms | 425 MB |
| **MiniLM-L12 multilingual, 8-bit (chosen)** | 25 | 36 | 0.680 | 0.8 s | 7 ms | 435 MB |

Chosen: the 8-bit MiniLM. It finds as many in the first five as the full model, with a third less
memory. Its scores also separate "nothing fits" from "this fits", which those of e5 do not, so weak
results can be left out. bge reads English only and fails on Hindi (1 of 5).

In a batch, the vectors of an 8-bit model depend a little on the other texts (up to 0.02 in cosine).
So texts are read one by one. It is as fast, and the same text always gets the same vector.

## 2. The whole search

The service "Search quality" (`memory.quality`) runs it. The limits in `search.py` were set on
the 23 "tune" questions. The table shows the other 32, run once after that: 26 with an answer and 6
that no note answers.

| Search | In first 5, 60 notes | Mean 1/place | In first 5, 1,000 notes | Mean 1/place | Nothing shown when no note answers |
|---|---|---|---|---|---|
| Words alone | 6 of 26 | 0.231 | 6 of 26 | 0.231 | 6 of 6 |
| Meaning alone | 21 of 26 | 0.705 | 21 of 26 | 0.703 | 5 of 6 |
| Links alone | 5 of 26 | 0.150 | 5 of 26 | 0.154 | 6 of 6 |
| All three | 22 of 26 | 0.697 | 21 of 26 | 0.70 to 0.72 | 5 of 6 |

The second half is not fully unseen. The model was chosen on all 43 questions, and the 0.30 limit
was first looked at on both halves. So these numbers are likely a little too good. The mean moves a
little from run to run, because notes with equal scores have no fixed order.

What this says:

- All three together are **not clearly better** than meaning alone here: one question more with 60
  notes, none more with 1,000. They are far better than words or links alone.
- Links help on questions about links: 3 of 3 in the first five.
- Words matter most when the model file is missing, and for exact names and numbers.
- Hindi in Latin letters is weak: 1 of 3.
- The 940 extra notes are made-up news about other companies. Real notes look more alike, so expect
  worse results with real ones. Part 7 should add the founder's own corrected questions.

## 3. When no note answers the question

A higher floor does not work. On the questions used for tuning, the best result scores 0.40 to 0.45
in cosine for three questions without an answer, and 0.40 to 0.47 for nine that have one. So the
floor stays at 0.30, and the search says "Nothing close was found. These are the nearest." when the
best cosine is under 0.46, no text holds half of the question's rare words, and no link fits.

0.46 was set on the 23 "tune" questions and five from a reviewer. Then it was measured once on
other questions. The 20 in `nothing_fits.json` were written and committed before the change.
"Answered" is the second half of the set and 20 questions from the reviewer.

| Questions | Asked | Nothing shown | Shown as only the nearest | Shown as found |
|---|---|---|---|---|
| No answer, nothing to do with money | 10 | 6 | 4 | 0 |
| No answer, about money | 10 | 2 | 8 | 0 |
| No answer, second half of the set | 6 | 5 | 1 | 0 |
| Answered | 46 | 4 | 11 | 31 |

- With 1,000 notes one of the 26 without an answer is shown as found: "What did Tata Steel earn last
  quarter?" fits the made-up news about other companies.
- The price: for 6 of the 46 answered questions the right note is among the first five, but the page
  says that nothing close was found. The notes are still shown, so nothing is hidden.
- A question about a company that is in the notes, whose answer is not, still counts as found.

## 4. Notes that are nearly the same

`memory.tidy` looks for the nearest notes of each note through the vector index. With 10,000 made-up
notes this step takes 2.7 s (57 s before) and the whole tidy 2 to 3.3 s. All 60 pairs that were put in
were shown. The index is
approximate, so it can miss a pair. Pairs are only proposed, never merged.

## 5. Which notes may leave Finbuzz by themselves

A note leaves (Obsidian folder, export) by itself only if every word of it is known and each sentence
is a general rule or explains a term, or if it is a public fact with a source. Everything else is held
back until the person lets it go. Before this, a list of private words decided, and it failed.

| List (`tests/app/`) | Rule at that time | Private notes let out | Harmless notes held back |
|---|---|---|---|
| `memory_wordings_second.py` | the old rule | 62 of 66 | not kept |
| `memory_wordings_second.py` | longer word lists, tuned on this list | 0 of 66 | 0 of 34 |
| `memory_wordings_third.py` | the same word lists, first run | 28 of 40 | not kept |
| `memory_wordings_fresh.py` | known shapes, first run | 0 of 40 | 12 of 30 |
| `memory_wordings_fresh.py` | known shapes with "never", "before", "when" | 0 of 40 | 4 of 30 |
| the two older lists | known shapes | 0 of 106 | 33 of 54 |
| the lead's own list, not seen here | known shapes | 0 of 30 | 10 of 12 |
| `memory_wordings_fourth.py` | the same, before general finance words | 2 of 25 | 28 of 30 |
| `memory_wordings_fourth.py` | with general finance words, stricter when "I" speaks | 0 of 25 | 4 of 30 |
| `memory_wordings_fourth.py` | the same with "much" and "like", added after that run | 0 of 25 | 1 of 30 |
| the three older lists | the same | 0 of 146 | 41 of 84 |

- "First run" of the fresh list lacked three words that had been written down beforehand but were not
  yet saved in the file. Nothing was added after seeing that list.
- The two that got out were "I hold only index funds" and "I short the index before every result".
  When somebody speaks, only words such as "never", "always" or "prefer" now make a rule.
- One author wrote the rule and all lists, so a stranger's notes can do worse.
- General statements that are no rule and no term, such as "Cement demand falls in the rainy season",
  are held back. Letting go takes one step, for one note or for a whole kind.
- **When the person opens a kind, only the word lists still protect it.** They recognise 16 of the 40
  fresh private notes, so 24 would leave, such as "Kavita wants her part back". The page says so when
  a kind is opened.
