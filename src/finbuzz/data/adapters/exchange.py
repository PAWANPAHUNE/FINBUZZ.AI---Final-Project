"""One price from the exchange's newest daily file, only to check that the files are as agreed.
The files themselves come through `collect`."""

from __future__ import annotations

import io
import zipfile
from datetime import date, timedelta

from finbuzz.data.adapters import adapter
from finbuzz.data.found import Ask, Found, Problem, broken
from finbuzz.data.nse_packet import read
from finbuzz.data.outside import Outside

DAYS_BACK = 6
"""Longer than any row of holidays."""


@adapter("nse_files", "cash")
def cash(ask: Ask, web: Outside) -> Found:
    from finbuzz.data.collect import FILES

    for back in range(DAYS_BACK):
        day = date.today() - timedelta(back)
        if day.weekday() > 4:
            continue
        try:
            body = web.get(FILES["cash"].address.format(day)).body
        except Problem as problem:
            if problem.code != "not_found":
                raise
            continue
        found = read(_unpacked(body), "cash.csv", day)[1]
        return Found(prices=[p for p in found.prices if p.symbol == ask.key])
    raise broken("no daily price file of the last days is there")


def _unpacked(body: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as packed, packed.open(packed.infolist()[0]) as part:
            return part.read(80_000_000).decode("utf-8-sig", errors="replace")
    except (zipfile.BadZipFile, IndexError, OSError, NotImplementedError, RuntimeError):
        raise broken("the daily price file is no packed table") from None
