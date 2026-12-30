# E12: how well is a chart read from a picture?

Run on 2026-12-26 on the founder's Mac. No model and no request to the outside. The pictures are
**our own drawings** (`tests/app/drawn_charts.py`) in the colours of common chart programs: light,
dark, outlines, black and white, averages, volume, a dotted last price, a logarithmic scale, lines.
**No screenshot of a real chart program was available, so the figures below are not proven for one.**

The prices are saved real prices of Nifty 50 members. Style, number of candles (30 to 250), size,
scaling and picture format are drawn by chance (`measure.py`). The right values are known, because
the drawing was made from them.

## Result

The rules were made on set 1 and corrected on sets 2, 3, 14 and 15. Sets 16 and 17 were only
counted. One rule that refuses doubtful lines was made stricter after that; the count stayed the
same.

| Sets 16 and 17, never looked at | PNG | JPEG |
|---|---|---|
| Pictures | 37 | 23 |
| Refused with a reason | 5 | 5 |
| Read with a wrong number of candles | 0 | 1 |
| Read | 32 | 17 |
| Values compared (open, high, low, close of each candle) | 12,582 | 6,570 |
| **More than 0.5% away** | **12 (0.1%)** | **204 (3.1%)** |
| Highest, lowest or last price more than 0.5% away | 0 of 32 | 2 of 17 |
| Pictures in which every value is within 0.5% | 28 | 9 |

The middle distance is 0.02%. One dot of these pictures is worth 0.02% to 0.2% of the price, and no
value can be read more closely than one dot. One picture takes about three seconds.

## What this means

- A screenshot saved as **PNG** can be trusted for the highest, lowest and last price. **JPEG**
  blurs thin lines. Finbuzz says so beside the result.
- The service compares every value with the calculated prices when the share and the last day are
  typed. The calculated prices decide.
- A wrongly read scale would move all values at once. A scale in which 1.250 may mean 1,250 is
  refused. Without a comparison look whether the highest price is where the picture has it.
- Not read: bars with ticks at their sides, two lines in one chart, a scale that is not at the edge
  of the picture.

## Again

    PYTHONPATH=src:. python experiments/e12_chart_pictures/measure.py <folder of prices> 16 30
