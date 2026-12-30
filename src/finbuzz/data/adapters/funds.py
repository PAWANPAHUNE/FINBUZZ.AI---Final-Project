"""Mutual fund values from AMFI, and from mfapi.in, which passes them on. AMFI's terms bar keeping a
large part of its site, so the list of schemes is only searched, never kept, and values are kept
only for schemes that were asked for."""

from __future__ import annotations

import csv
import io
import threading
import time
from datetime import date, datetime, timedelta
from functools import lru_cache

from finbuzz.data.adapters import adapter
from finbuzz.data.found import (
    Ask,
    Found,
    InstrumentRow,
    PriceRow,
    bar,
    broken,
    not_there,
    without_bad,
)  # fmt: skip
from finbuzz.data.outside import Outside

FIRST_DAY = date(2006, 4, 1)
MOST_NAMES = 25
LIST_SECONDS = 6 * 3600
SHORTEST_CODE = 5
RECENT = timedelta(30)
_one_download = threading.Lock()


@adapter("amfi", "values")
def values(ask: Ask, web: Outside) -> Found:
    """The key is AMFI's scheme code. One year in each request."""
    if not ask.key.isdigit():
        raise not_there("a fund is asked for by its AMFI number")
    found, names = [], []
    begin, today = max(ask.start or FIRST_DAY, FIRST_DAY), date.today()
    while begin <= today:
        end = min(begin + timedelta(364), today)
        rows, name = _between(web, ask.key, begin, end)
        found += rows
        names += [name] if name else []
        begin = end + timedelta(1)
    if not found:
        raise not_there(f"it has no values of scheme {ask.key}")
    fund = InstrumentRow(symbol=ask.key, market="IN", kind="fund", name=names[-1])
    return Found(prices=found, instruments=[fund])


def _between(web: Outside, scheme: str, begin: date, end: date) -> tuple[list[PriceRow], str]:
    raw = web.get(
        "https://www.amfiindia.com/api/nav-history",
        {"query_type": "historical_period", "from_date": begin, "to_date": end, "sd_id": scheme},
    ).json()  # fmt: skip
    return read_values(raw, scheme)


def _by_code(scheme: str, web: Outside) -> InstrumentRow | None:
    """The list of all funds is large and at times very slow. The last values name the fund too."""
    today = date.today()
    _, name = _between(web, scheme, today - RECENT, today)
    return InstrumentRow(symbol=scheme, market="IN", kind="fund", name=name) if name else None


def read_values(raw: dict, scheme: str) -> tuple[list[PriceRow], str]:
    data = raw.get("data")
    if not data:
        return [], ""  # No value in this year: the scheme is younger.
    try:
        groups = data["nav_groups"]
        made = without_bad(
            bar(date.fromisoformat(r["date"]), *[float(r["nav"])] * 4, 0)
            for group in groups for r in group["historical_records"]
        )  # fmt: skip
        rows = [PriceRow(market="FUND", symbol=scheme, bar=b) for b in made]
        return rows, groups[0]["nav_name"] if groups else ""
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise broken(f"the fund values have lost a part ({type(error).__name__})") from None


@adapter("amfi", "search")
def search(ask: Ask, web: Outside) -> Found:
    if ask.key.isdigit() and len(ask.key) >= SHORTEST_CODE and (known := _by_code(ask.key, web)):
        return Found(instruments=[known])
    with _one_download:  # Two searches at the same moment load the list once.
        text = _list_of(web, int(time.time() // LIST_SECONDS))
    return Found(instruments=read_schemes(text, ask.key))


@lru_cache(maxsize=1)
def _list_of(web: Outside, _: int) -> str:
    """Held in memory for some hours, never on the disk."""
    return web.get("https://portal.amfiindia.com/spages/NAVAll.txt").text()


def read_schemes(text: str, words: str) -> list[InstrumentRow]:
    """Schemes whose name holds every word. AMFI changes the order of its columns, so they are
    found by their titles."""
    lines = text.splitlines()
    titles = [t.strip() for t in lines[0].split(";")]
    if not {"Scheme Code", "Scheme Name", "Net Asset Value"} <= set(titles):
        raise broken("the scheme list has other columns")
    want = words.lower().split()
    found: list[InstrumentRow] = []
    for row in csv.reader(io.StringIO("\n".join(lines[1:])), delimiter=";"):
        if len(row) != len(titles):
            continue  # The name of a fund house or a class, on a line of its own.
        held = {t: v.strip() for t, v in zip(titles, row, strict=True)}
        parts = [held["Scheme Name"], held.get("Plan", ""), held.get("Option", "")]
        name = " - ".join(p for p in parts if p)
        if all(w in name.lower() or w == held["Scheme Code"] for w in want):
            isin = next((v for t, v in held.items() if "ISIN" in t and v.startswith("INF")), "")
            found.append(InstrumentRow(symbol=held["Scheme Code"], market="IN", kind="fund",
                                       name=name, isin=isin))  # fmt: skip
            if len(found) == MOST_NAMES:
                break
    return found


COPY = "https://api.mfapi.in/mf"


@adapter("mfapi", "values")
def copied(ask: Ask, web: Outside) -> Found:
    """All values since the scheme began come in one reply."""
    if not ask.key.isdigit():
        raise not_there("a fund is asked for by its AMFI number")
    rows, fund = read_copy(web.get(f"{COPY}/{ask.key}").json(), ask.key)
    kept = [r for r in rows if r.bar.day >= (ask.start or date.min)]
    if fund is None or not rows:
        raise not_there(f"it has no values of scheme {ask.key}")
    return Found(prices=kept, instruments=[fund])


def read_copy(raw: dict, scheme: str) -> tuple[list[PriceRow], InstrumentRow | None]:
    """An unknown number gets a reply without a name and without values."""
    try:
        about, held = raw["meta"], raw["data"]
        if about["scheme_name"] and str(about["scheme_code"]) != scheme:
            raise broken("it answered with another fund")
        made = without_bad(
            bar(datetime.strptime(r["date"], "%d-%m-%Y").date(), *[float(r["nav"])] * 4, 0)
            for r in held
        )  # fmt: skip
    except (KeyError, TypeError, ValueError) as error:
        raise broken(f"the fund values have lost a part ({type(error).__name__})") from None
    rows = [PriceRow(market="FUND", symbol=scheme, bar=b) for b in made]
    if not about["scheme_name"]:
        return [], None
    return rows, InstrumentRow(symbol=scheme, market="IN", kind="fund", name=about["scheme_name"],
                               isin=about.get("isin_growth") or "")  # fmt: skip


@adapter("mfapi", "search")
def copied_names(ask: Ask, web: Outside) -> Found:
    if ask.key.isdigit():
        _, fund = read_copy(web.get(f"{COPY}/{ask.key}/latest").json(), ask.key)
        return Found(instruments=[fund] if fund else [])
    listed = web.get(f"{COPY}/search", {"q": ask.key}).json()
    want = ask.key.lower().split()
    try:
        named = [(str(r["schemeCode"]), r["schemeName"]) for r in listed]
    except (KeyError, TypeError):
        raise broken("the search has lost a part") from None
    return Found(instruments=[
        InstrumentRow(symbol=code, market="IN", kind="fund", name=name) for code, name in named
        if all(w in name.lower() for w in want)
    ][:MOST_NAMES])  # fmt: skip
