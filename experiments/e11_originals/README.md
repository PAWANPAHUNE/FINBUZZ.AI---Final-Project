# E11 · Every original screener beside Finbuzz

Question: does Finbuzz give the same answer as the original script for the same input, and where not, why?
Done 2026-12-25 and 26. No model, no paid service, no request to the outside for the comparisons.

Two kinds of input:

- **Made-up prices and results**, in the tests: `tests/app/test_screens_originals.py`, `test_screens_growth.py`, `test_screens_conviction.py`, `test_screens_finviz.py`.
- **Real prices**: daily prices of the 50 members of the Nifty 50 from Yahoo, saved once by the lead for part 8, kept out of Git. Scripts: `compare.py`, `by_hand.py`, `filter_by_pandas.py`.

The original script runs unchanged in the closed box, directly, and once more through Finbuzz's service. Then every figure of the two tables is compared.

## Result by screener

| Original | Real prices, 50 shares | Differs? | Why |
|---|---|---|---|
| `stockbee-momentum-burst-screener` | 4 days | with our floors 0 of 748 figures; with its own floors 7 to 42 | Its floors are in dollars. There a rise of ₹0.90 counts as a burst, which is nothing for a share of ₹1,000. Ours: `OUR_FLOORS` in `stockbee.py`, named to the person as our choice |
| `stockbee-exhaustion-hammer-screener` | 6 days | with our floors 0 of 154; with its own 1 (score 73 and 72) | the same floors |
| `relative-strength-ranker` | 1 day, 4 methods in the tests | 0 of 350 | It stops at a symbol with `&`, so M&M gets a plain name on the way in and its own on the way out |
| `vcp-screener` | 1 day, 12 shares graded | 0 of 84; no share had a valid pattern that day | |
| `stockbee-20pct-study` | 10 shares, 1 year | 0 of 3; only one move was large enough | |
| `parabolic-short-trade-planner` | no share rose far enough | not proven on real prices; 0 in the tests | It accepts `--min-price`, `--min-adv-usd`, `--min-market-cap` and `--max-market-cap` and never reads them. Finbuzz applies such floors itself |
| `stockbee-episodic-pivot-analyzer` | not run: it needs dated news of each share | 0 in the tests | |
| `canslim-screener` | not run: it needs quarterly results on the day they came out | 0 in the tests | The part "M" uses the Nifty 50 and India VIX. Holdings of funds are asked from the person, because no program may fetch them |
| `us-undervalued-growth-screener` | not run: it needs estimates | rules compared in the tests | The original is a text for a model, without a script. Estimates are typed by the person |
| `stanley-druckenmiller-investment` | not run: it needs part 8 | 0 in the tests | Its reader does not know the word "moderate" that the original regime script writes, and takes a large *change* of regime for good news. Both are said beside the answer |
| `finviz-screener` | 3 days, all 28 measures of price and volume | 0 of 4,200 against a second calculation in pandas | The original only opens an American website, so it has no figures of its own. Of its 65 filter groups each has a measure, another service, or a reason why it is nowhere (`test_screens_finviz.py`) |

What always differs, for every screener:

- **Day names.** Most originals refuse a day on which the American exchange is closed. Finbuzz gives the days running names of American sessions and puts the Indian days back.
- **Prices.** Finbuzz gives the original prices corrected for splits and bonuses known on that day.
- **Shares left out** are named with the reason. Several originals drop them in silence.
- **Thresholds are American.** The answer says "not calibrated for India". A high grade says that a share fits the method, not that it will rise.

## One screen by hand

Relative strength on 24 December 2026: close on the closes 63, 126, 189 and 252 sessions before (22 September, 23 June, 18 March 2026, 15 December 2025), less one, weighted 40, 20, 20 and 20 percent. `by_hand.py` uses no code of the original and none of the screen.

| Share | 3 months | 6 | 9 | 12 | Weighted | Rank by hand | Finbuzz |
|---|---:|---:|---:|---:|---:|---:|---|
| KOTAKBANK | 23.59 | 26.98 | 35.86 | 16.90 | 25.38 | 1 | the same |
| HDFCBANK | 16.41 | 10.99 | 1.99 | -13.68 | 6.42 | 2 | the same |
| MARUTI | 8.54 | -1.64 | 1.40 | -19.40 | -0.51 | 3 | the same |
| INFY | 5.26 | 5.27 | -14.49 | -32.57 | -6.26 | 4 | the same |
| RELIANCE | -0.94 | -6.16 | -12.73 | -21.04 | -8.36 | 5 | the same |

For example KOTAKBANK: 0.4 × 23.59 + 0.2 × (26.98 + 35.86 + 16.90) = 9.44 + 15.95 = 25.38 (with all decimals).

## Faults this found, all corrected

- Ranking stopped for every list that holds M&M.
- With the 3 or 6 month method the 200-day filter let nothing through, because too few days were loaded.
- Beta was taken from an index that started two days later than the share.
- Yahoo fills some days (18 March 2025, 15 January 2026) with the last close and no volume. They counted as days of trading.
- Yahoo corrected TRENT's bonus of June 2026 only from 1 January 2026 on, so the share seemed to fall by a third in one night. The price book now corrects this. Prices saved before still hold the fault and have to be fetched again; in the comparisons above both sides had the same wrong days.
- The split of Tata Motors in October 2025 looked like a loss of 40%. Such a fall, larger than any limit allows and without an event that explains it, is refused with the reason.
- TCS has impossible prices from 2003 to 2005 in Yahoo's data.

## What this does not prove

- That the methods earn money in India. Nothing here is a test of results.
- The figures from accounts (price on profit, margins, growth) against real reports. The formulas are checked by hand on made-up accounts.
