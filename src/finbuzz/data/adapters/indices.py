"""Who was in an index on which day, and old names of shares: an open project that reads the
exchange's own notices (india-index-pit-universe, MIT)."""

from __future__ import annotations

import csv
import io
from datetime import date, timedelta

from finbuzz.data.adapters import adapter
from finbuzz.data.found import Ask, Found, InstrumentRow, MemberRow, Rename, broken
from finbuzz.data.found import not_there as unknown
from finbuzz.data.outside import Outside

HOME = "https://raw.githubusercontent.com/marketcalls/india-index-pit-universe/main"
# Stands in for a company that was split off and not yet listed. It never had a price.
NO_SHARE = "DUMMY"


@adapter("index_history", "members")
def members(ask: Ask, web: Outside) -> Found:
    if not ask.key.isalnum():
        raise unknown(f"{ask.key} is not an index it knows")
    report = web.get(f"{HOME}/build_report.json").json()
    about = report.get(ask.key)
    if not about:
        raise unknown(f"it has no members of {ask.key}")
    try:
        group, last = about["group"], date.fromisoformat(about["end"])
    except (KeyError, ValueError):
        raise broken("the report of the index lists has another shape") from None
    if group not in ("broad", "sectoral"):
        raise broken("it names a group we do not know")
    text = web.get(f"{HOME}/{group}/intervals/{ask.key}.csv").text()
    return read_members(text, ask.key, last)


def read_members(text: str, index: str, last: date) -> Found:
    """Their end day is the first day without the share."""
    rows, names = [], {}
    try:
        for r in csv.DictReader(io.StringIO(text)):
            if NO_SHARE in r["symbol_at_entry"] or NO_SHARE in r["current_symbol"]:
                continue
            symbol = r["current_symbol"]
            until = date.fromisoformat(r["end"]) - timedelta(1) if r["end"] else None
            rows.append(
                MemberRow(index=index, symbol=symbol, since=date.fromisoformat(r["start"]),
                          until=until, known_to=last)
            )  # fmt: skip
            names[symbol] = r["company"]
    except (KeyError, ValueError, TypeError) as error:
        raise broken(f"a member row has lost a part ({type(error).__name__})") from None
    if not rows:
        raise broken(f"the member list of {index} is empty")
    shares = [InstrumentRow(symbol=s, market="IN", kind="share", name=n) for s, n in names.items()]
    return Found(members=rows, instruments=shares)


@adapter("index_history", "renames")
def renames(ask: Ask, web: Outside) -> Found:
    return Found(renames=read_renames(web.get(f"{HOME}/symbol_renames.csv").text()))


def read_renames(text: str) -> list[Rename]:
    try:
        return [
            Rename(old=r["old_symbol"], new=r["new_symbol"],
                   day=date.fromisoformat(r["effective_date"]))
            for r in csv.DictReader(io.StringIO(text))
            if r["type"] == "symbol change" and r["old_symbol"] != r["new_symbol"]
        ]  # fmt: skip
    except (KeyError, ValueError, TypeError) as error:
        raise broken(f"a rename has lost a part ({type(error).__name__})") from None
