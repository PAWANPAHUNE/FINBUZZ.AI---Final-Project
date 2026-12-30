"""Reads the files that the exchange offers for download. A file is known by its columns, because
people rename files. Nothing here opens a connection: `collect` or the user saves the files."""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Callable
from datetime import date, datetime
from math import gcd
from statistics import median
from typing import NamedTuple

from finbuzz.data.contracts import Bar, Contract
from finbuzz.data.found import (
    ActionRow,
    ContractRow,
    DayRow,
    EventRow,
    FigureRow,
    Found,
    InstrumentRow,
    MemberRow,
    PaperRow,
    PriceRow,
    Problem,
    Rename,
    bar,
)  # fmt: skip
from finbuzz.data.purposes import kinds_of, read_purpose
from finbuzz.data.symbols import clean

Row = dict[str, str]


class Format(NamedTuple):
    name: str
    needs: frozenset[str]
    read: Callable[[list[Row], str, date], Found]


FORMATS: list[Format] = []
SERIES = {"EQ": 0, "BE": 1, "BZ": 2, "SM": 3, "ST": 4, "RR": 5, "IV": 6, "GB": 7}
"""Series that are kept. When a share is in two of them on one day, the first counts."""
KINDS = {"RR": "reit", "IV": "invit", "GB": "gold_bond"}
"""Trusts and gold bonds are no shares. All other series are shares and ETFs."""
CRORE_SERIES = {"FII": "in.fii_cash", "DII": "in.dii_cash"}
_BAN = re.compile(r"ban for trade date\s+(\d{1,2}-\w{3}-\d{4})", re.IGNORECASE)
_AS_ON = re.compile(r"as on\s+(\w{3} \d{1,2},? ?\d{4})", re.IGNORECASE)
_OPEN = re.compile(r"open\s*interest|(?<![a-z])oi(?![a-z])", re.IGNORECASE)
_TRADED = re.compile(r"volume|(?<![a-z])vol(?![a-z])", re.IGNORECASE)
_LIST = re.compile(r"ind_(nifty[a-z0-9_]*?)_?list", re.IGNORECASE)
_ISIN = re.compile(r"^IN[A-Z0-9]{10}$")
_DATES = ("%Y-%m-%d", "%d-%b-%Y", "%d-%B-%Y", "%d-%m-%Y", "%d/%m/%Y", "%d %b %Y", "%b %d %Y",
          "%d-%b-%y")  # fmt: skip


def form(name: str, *needs: str) -> Callable:
    def wrap(read: Callable) -> Callable:
        FORMATS.append(Format(name, frozenset(needs), read))
        return read

    return wrap


def refuse(why: str) -> Problem:
    return Problem("file_refused", why)


def read(text: str, name: str, saved_on: date) -> tuple[str, Found]:
    """What the file is, and its rows. Raises `Problem` with a reason for the user."""
    lines = text.lstrip("\ufeff").splitlines()
    if lines and (ban := _BAN.search(lines[0])):
        return "ban list", _bans(lines[1:], day_of(ban[1]))
    for skipped in (0, 1):  # Some files have a title above the columns.
        rows = list(csv.reader(io.StringIO("\n".join(lines[skipped:]))))
        titles = [_title(t) for t in rows[0]] if rows else []
        for known in FORMATS:
            if known.needs <= set(titles):
                table = [dict(zip(titles, (c.strip() for c in r), strict=False))
                         for r in rows[1:] if len(r) >= 2]  # fmt: skip
                if skipped and (match := _AS_ON.search(lines[0])):
                    saved_on = day_of(match[1].replace(",", ""))
                    name = f"{name} {saved_on:%d%m%Y} {lines[0]}"
                return known.name, known.read(table, name, saved_on)
    raise refuse("its columns are not those of a file Finbuzz knows")


def _title(text: str) -> str:
    return re.sub(r"[^a-z0-9%/]+", " ", text.lower()).strip()


def day_of(text: str) -> date:
    for shape in _DATES:
        try:
            return datetime.strptime(text.strip().title(), shape).date()
        except ValueError:
            continue
    raise refuse(f"{text[:20]!r} is not a date")


def number(text: str | None) -> float | None:
    bare = (text or "").replace(",", "").strip()
    try:
        return float(bare)
    except ValueError:
        return None


def _bar(day: date, values: list[str | None]) -> Bar | None:
    """None when the day had no trade or the row makes no sense."""
    first, high, low, close, volume = (number(v) for v in values)
    if close is None or close <= 0:
        return None
    first, high, low = first or close, high or close, low or close
    if not low <= min(first, close) <= max(first, close) <= high:
        return None
    return bar(day, first, high, low, close, volume or 0)


def some(rows: list, what: str) -> list:
    if not rows:
        raise refuse(f"it has no {what} that can be read")
    return rows


# Daily prices of shares


def _shares(rows: list[Row], names: dict[str, str]) -> Found:
    """`names`: ours -> the column in this format."""
    best: dict[str, tuple[int, PriceRow, Row]] = {}
    known: list[InstrumentRow] = []
    bad = 0
    for r in rows:
        rank = SERIES.get(r[names["series"]].strip())
        if rank is None:
            continue
        symbol = r[names["symbol"]].strip().upper()
        bar = _bar(day_of(r[names["day"]]),
                   [r[names[k]] for k in ("open", "high", "low", "close", "volume")])  # fmt: skip
        if bar is None:
            bad += 1
            continue
        if symbol not in best or rank < best[symbol][0]:
            best[symbol] = rank, PriceRow(market="IN", symbol=symbol, bar=bar), r
    made = some([p for _, p, _ in best.values()], "prices")
    if bad > 0.05 * len(made):
        raise refuse(f"{bad} of its rows have impossible prices")
    if "isin" in names:
        known = [
            InstrumentRow(symbol=s, market="IN", name=s, isin=r[names["isin"]],
                          kind=KINDS.get(r[names["series"]], "share"))
            for s, (_, _, r) in best.items()
            if r[names["isin"]].startswith("INE") or r[names["series"]] in KINDS
        ]  # fmt: skip
    figures, papers = [], []
    if "value" in names and "isin" in names:
        papers = [
            PaperRow(symbol=s, isin=r[names["isin"]], bar=p.bar,
                     value=number(r[names["value"]]) or 0,
                     kind=_kind(r[names["series"]], r[names["isin"]]))
            for s, (_, p, r) in best.items() if _ISIN.match(r[names["isin"]])
        ]  # fmt: skip
    if "delivered" in names:
        figures = [
            _daily("delivery_percent", s, p.bar.day, share, "%")
            for s, (_, p, r) in best.items()
            if (share := number(r[names["delivered"]])) is not None
        ]
    return Found(prices=made, papers=papers, instruments=known, figures=figures)


def _kind(series: str, isin: str) -> str:
    """The ISIN of a fund begins with INF. All funds in the exchange's list are ETFs."""
    return KINDS.get(series) or ("etf" if isin.startswith("INF") else "share")


def _daily(name: str, subject: str, day: date, value: float, unit: str) -> FigureRow:
    return FigureRow(
        market="IN" if subject != name else "", subject=subject, name=name, period="day",
        period_end=day, value=value, unit=unit, known_on=day,
    )  # fmt: skip


@form("daily prices", "traddt", "sgmt", "tckrsymb", "sctysrs", "clspric", "opnintrst", "optntp")
def udiff(rows: list[Row], name: str, saved_on: date) -> Found:
    segments = {r["sgmt"] for r in rows}
    if segments == {"CM"}:
        return _shares(rows, {
            "symbol": "tckrsymb", "series": "sctysrs", "day": "traddt", "open": "opnpric",
            "high": "hghpric", "low": "lwpric", "close": "clspric", "volume": "ttltradgvol",
            "isin": "isin", "value": "ttltrfval"})  # fmt: skip
    if segments == {"FO"}:
        return _udiff_contracts(rows)
    raise refuse("it is for a market segment Finbuzz does not read")


@form("daily prices (old format)", "symbol", "series", "tottrdqty", "tottrdval", "timestamp",
      "isin")  # fmt: skip
def old_prices(rows: list[Row], name: str, saved_on: date) -> Found:
    return _shares(rows, {
        "symbol": "symbol", "series": "series", "day": "timestamp", "open": "open", "high": "high",
        "low": "low", "close": "close", "volume": "tottrdqty", "isin": "isin",
        "value": "tottrdval"})  # fmt: skip


@form("daily prices with delivery", "symbol", "series", "date1", "ttl trd qnty", "deliv per")
def with_delivery(rows: list[Row], name: str, saved_on: date) -> Found:
    return _shares(rows, {
        "symbol": "symbol", "series": "series", "day": "date1", "open": "open price",
        "high": "high price", "low": "low price", "close": "close price",
        "volume": "ttl trd qnty", "delivered": "deliv per"})  # fmt: skip


@form("index prices", "index name", "index date", "closing index value", "p/e")
def index_prices(rows: list[Row], name: str, saved_on: date) -> Found:
    prices, figures = [], []
    for r in rows:
        try:
            symbol = clean(r["index name"])
        except Problem:
            continue  # A strategy index whose name cannot be a symbol.
        day = day_of(r["index date"])
        bar = _bar(day, [r[f"{k} index value"] for k in ("open", "high", "low", "closing")]
                   + [r.get("volume")])  # fmt: skip
        if bar:
            prices.append(PriceRow(market="IN", symbol=symbol, bar=bar))
        for ours, theirs, unit in (("pe", "p/e", "x"), ("pb", "p/b", "x"),
                                   ("dividend_yield", "div yield", "%")):  # fmt: skip
            if (value := number(r.get(theirs))) is not None:
                figures.append(_daily(ours, symbol, day, value, unit))
    return Found(prices=some(prices, "index prices"), figures=figures)


# Futures and options


_CONTRACT = ("opnpric", "hghpric", "lwpric", "clspric", "sttlmpric", "opnintrst", "chnginopnintrst")


def _udiff_contracts(rows: list[Row]) -> Found:
    kinds = {"STF": "future", "IDF": "future"}
    futures = [r for r in rows if r["fininstrmtp"] in kinds and (number(r["ttltradgvol"]) or 0) > 0]
    # The volume column counts lots in some files and shares in others. The money tells which.
    ratios = [
        number(r["ttltrfval"]) / (number(r["ttltradgvol"]) * number(r["clspric"]))
        for r in futures if number(r["clspric"]) and number(r["ttltrfval"])
    ]  # fmt: skip
    in_lots = bool(ratios) and median(ratios) > 2
    made = []
    for r in rows:
        lot = int(number(r["newbrdlotqty"]) or 0)
        kind = kinds.get(r["fininstrmtp"]) or {"CE": "call", "PE": "put"}.get(r["optntp"])
        if kind is None or not r["xprydt"]:
            continue
        volume = (number(r["ttltradgvol"]) or 0) * (lot if in_lots else 1)
        values = [r[k] for k in _CONTRACT]
        contract = _contract(kind, day_of(r["xprydt"]), number(r["strkpric"]), volume, lot, values)
        spot = number(r["undrlygpric"]) or None
        made.append(ContractRow(symbol=clean(r["tckrsymb"]), day=day_of(r["traddt"]), spot=spot,
                                contract=contract))  # fmt: skip
    return Found(contracts=some(made, "futures or options"))


def _contract(
    kind: str, expiry: date, strike: float | None, volume: float, lot: int, values: list[str]
) -> Contract:
    first, high, low, close, settle, held, change = (number(v) or 0 for v in values)
    return Contract(
        kind=kind, expiry=expiry, strike=None if kind == "future" else strike, open=first,
        high=high, low=low, close=close, settle=settle or close, volume=volume,
        open_interest=held, oi_change=change, lot_size=lot or None,
    )  # fmt: skip


@form("daily futures and options (old format)", "instrument", "symbol", "expiry dt", "strike pr",
      "option typ", "contracts", "open int")  # fmt: skip
def old_contracts(rows: list[Row], name: str, saved_on: date) -> Found:
    lots = _old_lots(rows)
    made = []
    for r in rows:
        kind = {"CE": "call", "PE": "put", "XX": "future"}.get(r["option typ"])
        if kind is None:
            continue
        size, lot = lots.get(r["symbol"], (0, 0))
        contract = _contract(kind, day_of(r["expiry dt"]), number(r["strike pr"]),
                             (number(r["contracts"]) or 0) * size, lot,
                             [r[k] for k in ("open", "high", "low", "close", "settle pr",
                                             "open int", "chg in oi")])  # fmt: skip
        made.append(ContractRow(symbol=clean(r["symbol"]), day=day_of(r["timestamp"]),
                                contract=contract))  # fmt: skip
    return Found(contracts=some(made, "futures or options"))


def _old_lots(rows: list[Row]) -> dict[str, tuple[float, int]]:
    """The old file does not name the lot. The money of the futures gives its size, and what all
    open positions can be divided by gives the exact number, when the two agree."""
    found = {}
    for symbol in {r["symbol"] for r in rows}:
        mine = [r for r in rows if r["symbol"] == symbol]
        sizes = [
            number(r["val inlakh"]) * 1e5 / (number(r["contracts"]) * number(r["close"]))
            for r in mine
            if r["option typ"] == "XX" and number(r["contracts"]) and number(r["close"])
        ]
        if not sizes:
            continue
        about, exact = median(sizes), 0
        for r in mine:
            exact = gcd(exact, int(number(r["open int"]) or 0))
        sure = exact and abs(exact - about) <= 0.03 * about
        found[symbol] = (exact, exact) if sure else (about, 0)
    return found


def _bans(lines: list[str], day: date) -> Found:
    symbols = [p[1].strip() for line in lines if len(p := line.split(",")) >= 2 and p[1].strip()]
    return Found(events=[
        EventRow(market="IN", kind="fo_ban", day=day, symbol=s, known_on=day,
                 title="No new futures or options positions allowed") for s in symbols
    ])  # fmt: skip


# Who traded


@form("participants' open positions", "client type", "future index long", "option index call long")
def participants(rows: list[Row], name: str, saved_on: date) -> Found:
    """The file of a day's trades has the same columns, and read as positions it turns the side."""
    if not re.search(r"\d{8}", name):
        raise refuse("neither its name nor its title says for which day it is")
    if _TRADED.search(name) or not _OPEN.search(name):
        raise refuse("its name and title do not say that it holds open interest. The file with "
                     "the traded contracts has the same columns; save the one called "
                     "fao_participant_oi and keep its name")  # fmt: skip
    made = []
    for r in rows:
        who = r["client type"].lower()
        if who not in ("client", "dii", "fii", "pro"):
            continue
        for title, text in r.items():
            if title == "client type" or (value := number(text)) is None:
                continue
            series = f"in.{who}_{title.replace(' ', '_')}"
            made.append(_daily(series, series, saved_on, value, "contracts"))
        long, short = number(r["future index long"]), number(r["future index short"])
        if long is not None and short is not None:
            series = f"in.{who}_index_futures_net"
            made.append(_daily(series, series, saved_on, long - short, "contracts"))
    return Found(figures=some(made, "positions"))


@form("FII and DII cash", "category", "date")
def cash(rows: list[Row], name: str, saved_on: date) -> Found:
    made = []
    for r in rows:
        series = next((s for who, s in CRORE_SERIES.items() if who in r["category"].upper()), None)
        for part in ("buy", "sell", "net"):
            text = next((v for k, v in r.items() if k.startswith(part)), None)
            if series and (value := number(text)) is not None:
                full = f"{series}_{part}"
                made.append(_daily(full, full, day_of(r["date"]), value, "INR crore"))
    return Found(figures=some(made, "amounts"))


# Lists


@form("members of an index", "company name", "industry", "symbol", "isin code")
def index_list(rows: list[Row], name: str, saved_on: date) -> Found:
    """The file names neither the index nor its day: the index is in the file's name, and the day
    is when it was saved."""
    match = _LIST.search(name)
    if not match:
        raise refuse("keep the name it was downloaded with, such as ind_nifty50list.csv")
    index = clean(match[1].replace("_", ""))
    symbols = [r["symbol"].upper() for r in rows if r["symbol"]]
    return Found(
        members=[MemberRow(index=index, symbol=s, since=saved_on, known_to=saved_on)
                 for s in some(symbols, "members")],
        instruments=[
            InstrumentRow(symbol=r["symbol"].upper(), market="IN", kind="share",
                          name=r["company name"], isin=r["isin code"], sector=r["industry"])
            for r in rows if r["symbol"]
        ],
    )  # fmt: skip


@form("listed shares", "symbol", "name of company", "date of listing", "isin number")
def listed(rows: list[Row], name: str, saved_on: date) -> Found:
    return Found(instruments=[
        InstrumentRow(symbol=r["symbol"].upper(), market="IN", kind="share",
                      name=r["name of company"], isin=r["isin number"],
                      listed_on=day_of(r["date of listing"]))
        for r in some(rows, "shares")
    ])  # fmt: skip


@form("listed ETFs", "symbol", "underlying", "dateoflisting", "isinnumber")
def etfs(rows: list[Row], name: str, saved_on: date) -> Found:
    title = next((k for k in rows[0] if k.startswith("securityname")), "underlying") if rows else ""
    return Found(instruments=[
        InstrumentRow(symbol=r["symbol"].upper(), market="IN", kind="etf", name=r[title],
                      isin=r["isinnumber"], industry=r["underlying"],
                      listed_on=day_of(r["dateoflisting"]))
        for r in some(rows, "ETFs")
    ])  # fmt: skip


NAMES_SINCE = date(2016, 1, 1)
"""An older change concerns no price that Finbuzz holds from the exchange."""


@form("changed symbols", "old symbol", "new symbol", "effective date")
def changed(rows: list[Row], name: str, saved_on: date) -> Found:
    renames = [
        Rename(old=r["old symbol"].upper(), new=r["new symbol"].upper(), day=day)
        for r in some(rows, "changed symbols")
        if (day := day_of(r["effective date"])) >= NAMES_SINCE
        and r["old symbol"] and r["new symbol"] and r["old symbol"] != r["new symbol"]
    ]  # fmt: skip
    return Found(renames=renames)


@form("trading holidays", "date", "day", "description")
def holidays(rows: list[Row], name: str, saved_on: date) -> Found:
    return Found(days=[
        DayRow(market="IN", day=day_of(r["date"]), open=False, title=r["description"])
        for r in some(rows, "holidays")
    ])  # fmt: skip


@form("special trading days", "date", "open", "title")
def special(rows: list[Row], name: str, saved_on: date) -> Found:
    """A list of your own, for sessions on a Saturday or on Diwali."""
    return Found(days=[
        DayRow(market="IN", day=day_of(r["date"]), title=r["title"],
               open=r["open"].lower() in ("yes", "true", "1"))
        for r in some(rows, "days")
    ])  # fmt: skip


# What companies do

MOST_TEXT = 500


@form("corporate actions", "symbol", "purpose", "ex date")
def corporate_actions(rows: list[Row], name: str, saved_on: date) -> Found:
    actions, events = [], []
    seen = set()
    for r in rows:
        if number(r["ex date"]) is not None or r["ex date"] in ("", "-"):
            continue
        symbol, day, text = r["symbol"].upper(), day_of(r["ex date"]), r["purpose"][:MOST_TEXT]
        # The list names one event again for each series of the share.
        if (key := (symbol, day, " ".join(text.lower().split()))) in seen:
            continue
        seen.add(key)
        found = read_purpose(text)
        for kind, value in found:
            actions.append(ActionRow(market="IN", symbol=symbol, kind=kind, ex_day=day,
                                     value=value))  # fmt: skip
        events += [EventRow(market="IN", kind=kind, day=day, symbol=symbol, title=text[:300])
                   for kind in sorted(kinds_of(text))]  # fmt: skip
    return Found(actions=actions, events=some(events, "corporate actions"))


@form("company events", "symbol", "purpose", "details", "date")
def company_events(rows: list[Row], name: str, saved_on: date) -> Found:
    return Found(events=[
        EventRow(market="IN", day=day_of(r["date"]), symbol=r["symbol"].upper(),
                 kind="results" if "result" in r["purpose"].lower() else "board_meeting",
                 title=r["purpose"][:300], detail=r["details"][:1000], known_on=saved_on)
        for r in some(rows, "events")
    ])  # fmt: skip
