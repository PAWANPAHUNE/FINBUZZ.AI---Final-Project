# E9: how well are scanned filings read?

Run on 2026-12-25 on the founder's Mac. Every page is made up (`scans.py`): 20 pages in a set, with
27 figures and 7 table rows each, five typefaces, and the faults of an office scanner. The rules in
`src/finbuzz/files/scans.py` were made on set 20261225. Sets 7 and 8 were drawn and read after that,
once each, with rupee signs from four more typefaces.

## What was wrong

Finbuzz read a scan once, with tesseract. That program has no rupee sign and mostly takes it for a
digit: **₹52,611 became 152,611, also on a perfectly clean page.** Nothing showed that it was wrong.

## Result

Figures that are right, and figures that are on no page:

| Set | Pages | Figures | Once: right, wrong | Twice and checked: right, wrong |
|---|---|---|---|---|
| 20261225 | 16 with one fault or none | 435 | 382, 67 | 346, **0** |
| 20261225 | 4 with all faults at once | 108 | 50, 72 | 38, **6** |
| 7 (unseen) | 16 | 434 | 404, 37 | 373, **5** |
| 7 (unseen) | 4 with all faults | 110 | 56, 63 | 44, **3** |
| 8 (unseen) | 16 | 437 | 416, 30 | 385, **1** |
| 8 (unseen) | 4 with all faults | 109 | 65, 55 | 48, **5** |

On the 40 unseen pages wrong figures fall from 185 to 14. The price: 91 of 941 right figures become
a visible gap, "[figure not sure]". A gap sends the reader to the page, a wrong figure does not.

**Kept.** Finbuzz reads each scanned page with two sets of learned letters (`eng`, `script/Latin`).
A figure stays only if both readings have it and it is written like a figure of that page: Indian
groups on an Indian page, no zero in front, no lone bracket where a rupee sign may stand.

What still slips through is mostly a small amount without a comma, such as ₹5.78 read as 115.78.

## Apple's reader (`ocrmac`)

On the first set it is better than one reading by tesseract and five times faster: 422 right and 14
wrong on the 16 pages, 76 and 55 on the other four. It is **not used**:

- The call of `ocrmac` 1.0.1 waited for the neural chip and never came back. `apple.py` asks for the
  processor only, and then a page takes 0.2 seconds.
- In the closed box it reads nothing. It wants to write outside the box, into the user's caches, and
  opening the box for that would open it for a hostile file too.
- Alone it makes more wrong figures than two checked readings.

As a third reading it could close some gaps. That needs the package `pyobjc-framework-Vision` (MIT)
and a way to run it safely.
