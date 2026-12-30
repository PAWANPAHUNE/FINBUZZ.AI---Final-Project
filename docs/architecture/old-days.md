# Old days: every Indian share since 2016

Yahoo forgets a share when it leaves the exchange, and corrects old prices without saying so. NSE's own archive has both right, so real prices and corrections of Indian shares rest on it. Yahoo is the check beside it and fills the days that are not here yet.

## The files

All under `https://nsearchives.nseindia.com`, without a key. Source `nse_old_days` in `sources.yaml`; its rows count as `nse_files` and have the same terms: nothing of them goes to a hosted model.

| File | Used for | Days |
| --- | --- | --- |
| `cmDDMMMYYYYbhav.csv.zip` | prices | up to 5 July 2024 |
| `BhavCopy_NSE_CM_…` | prices | from 8 July 2024 |
| `PRDDMMYY.zip`, the table `Bc` in it | splits, bonuses, dividends, rights, demergers | one a week up to 2021, every three days from 2022 |

One list a week named all of 276 ex-days in whole weeks of 2018, 2020 and 2021. Later lists drop a day sooner: one a week missed 10 of 34 in June 2025, Monday, Wednesday and Friday none.

## The pass (`data/old_days.py`)

- Off until a person presses "Start it" on the page Sources. "Pause it" stops it after the file it is at.
- One file at a time with at least five seconds between two, only while nothing else waits, and not on a battery below 20 percent. About 4,000 files, 6 to 8 hours. The newest year comes first.
- A refusal (403, 429) ends it until a person starts it again. So do six files in a row that cannot be read.
- A file that fails for another reason is asked for again a day later, three times in all where it came and could not be read. The older files do not wait for it.
- `market.old_files` keeps what came of each file for good, so a day that is here is never asked for again. A file with fewer than 1,000 shares was cut off and does not count as its day.

## Room

Measured on 23 real days and on two years filled up from them: 45 MB for a year like 2018, 75 MB for one like 2025, index included. All of it is about 600 MB: three real years (2.2 million rows) took 216 MB.

## From files to prices

1. `data/papers.py` joins the ISINs and symbols of one share: the same ISIN; the same symbol with the same issuer or on neighbouring days; NSE's list of changed symbols. What is not proved stays apart and is named.
2. `data/corrections.py` decides by how much old prices are corrected. NSE's price divided by Yahoo's shows each correction, also one that Yahoo does not name. Where the two disagree the price of that day decides. What nothing decides is named, and those prices are not corrected. Where Yahoo has no word, NSE's counts unless the price clearly denies it. A correction that nobody names counts only if NSE's own two prices do not deny it.
3. `data/real_prices.py` gives the rows: NSE's where they are here, Yahoo's lifted to that level between them. A demerger or rights issue corrects old prices and no volume, and `risk/losses.py` takes it back where a price is compared with one a person typed.
4. In a test, a demerger or rights issue pays the holder the part that left, as money. A share that is in none of 60 files in a row counts as gone (merged, delisted or suspended: the files do not say which) and is sold at its last price; before the 60th file nobody knows it. Of the shares away for 60 files in 2024 to 2026, 74 never came back and 40 did. NSE's files name no exchange ratio of a merger, so none is booked. For a share that Yahoo does not have, a day whose file does not name it is a day without a trade and no hole. The practice account names a demerger, a rights issue and the end of a share, and books nothing for them.

## Futures: not fetched, what it would take

`foDDMMMYYYYbhav.csv.zip` holds every contract of a day. One file of 2022 is 750 kB, later ones up to 1.4 MB, so 2016 to today would be about 2,700 files, 2.5 GB to download and 4 to 5 hours. Of each file only the two nearest expiries of index and share futures would stay, about 400 rows, so about 80 MB in all. The files are read and thrown away, so the disk is no obstacle. What is missing in the program: a table for old contracts, the lot size of each past expiry (it is in the new form and not in the old one), and rolling and margin in the tester (`p11-e`).
