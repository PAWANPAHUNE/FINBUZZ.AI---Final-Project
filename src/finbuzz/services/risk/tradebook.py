"""Reads the text of a broker's trade file. Only known columns are used, whatever else is there."""

from __future__ import annotations

import csv
import io
from dataclasses import replace
from datetime import date, datetime, time
from decimal import Decimal

from finbuzz.files import layouts, units
from finbuzz.files.holdings import ABROAD, abroad, is_isin
from finbuzz.files.holdings import Trade as Statement
from finbuzz.files.reader import Document
from finbuzz.finance.trades import Fill, by_time
from finbuzz.services import written

# Names of the same column in the files of different brokers, in lower case.
NAMES = {
    "symbol": ("symbol", "tradingsymbol", "trading symbol", "scrip", "stock", "ticker"),
    "day": ("trade_date", "trade date", "date", "day"),
    "at": ("order_execution_time", "order execution time", "trade time", "time", "at"),
    "side": ("trade_type", "trade type", "buy/sell", "transaction type", "side", "type"),
    "quantity": ("quantity", "qty", "qty.", "filled quantity"),
    "price": ("price", "trade price", "avg price", "average price", "rate"),
    "charges": ("charges", "total charges", "fees"),
    "number": ("trade_id", "trade id", "trade no", "trade no.", "trade number"),
}
NEEDED = ("symbol", "day", "side", "quantity", "price")
DAYS = ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%b-%Y", "%d %b %Y")
SIDES = {"buy": "buy", "b": "buy", "sell": "sell", "s": "sell"}
MOST_ROWS = 20_000
FOREIGN = "foreign money"


class Unreadable(ValueError):
    """The text says which row and why, without quoting the file."""


def read(text: str) -> tuple[list[Fill], int]:
    """The trades in the order they happened, and how many rows were there twice."""
    rows = csv.reader(io.StringIO(text.strip().lstrip("\ufeff")))
    header = [c.strip().lower() for c in next(rows, [])]
    places = {n: next((header.index(a) for a in names if a in header), None)
              for n, names in NAMES.items()}  # fmt: skip
    if missing := [n for n in NEEDED if places[n] is None]:
        raise Unreadable(f"these columns are missing in the first row: {', '.join(missing)}")
    fills, seen, twice = [], set(), 0
    for number, row in enumerate(rows, 2):
        if not any(c.strip() for c in row):
            continue
        if number > MOST_ROWS:
            raise Unreadable(f"the file has more than {MOST_ROWS:,} rows")
        if any(c.strip() for c in row[len(header) :]):
            raise Unreadable(f"row {number} has more values than the first row has names. Write "
                             "numbers without commas")  # fmt: skip
        cells = {n: row[p].strip() if p is not None and p < len(row) else ""
                 for n, p in places.items()}  # fmt: skip
        fill = _fill(cells, number)
        # The same trade number may be used again for another share or on another day.
        same = (cells["number"], fill.day, fill.symbol, fill.side)
        if cells["number"] and same in seen:
            twice += 1
            continue
        seen.add(same)
        fills.append(fill)
    if not fills:
        raise Unreadable("there is no trade in it")
    return in_order(fills), twice


def currencies(text: str) -> set[str]:
    """What the columns of currencies say. A trade abroad that names none is in foreign money."""
    rows = csv.reader(io.StringIO(text.strip().lstrip("\ufeff")))
    header = next(rows, [])
    places = [n for n, c in enumerate(header) if layouts.names_money(c)]
    bare = [c.strip(" .").lower() for c in header]
    priced = [n for n in places if layouts.names_price_money(header[n])]
    where = [n for n, c in enumerate(bare) if c in ("exchange", "exch")]
    market = [n for n, c in enumerate(bare) if c == "market"]
    isin = [n for n, c in enumerate(bare) if c in ("isin", "isin code")]
    found = set()
    for row in rows:

        def cell(at: list[int], row: list[str] = row) -> list[str]:
            return [row[n].strip().upper() for n in at if n < len(row) and row[n].strip()]

        price = {units.code(c) for c in cell(priced)} - {""}
        said = price | {units.code(c) for c in cell(places)} - {"", "INR"}
        # A "market" column may also say "EQ" or "CM", so only names that are known count there.
        outside = (
            any(abroad(e, "") for e in cell(where))
            or any(e in ABROAD for e in cell(market))
            or any(is_isin(i) and abroad("", i) for i in cell(isin))
        )
        found |= said or ({FOREIGN} if outside and not price else set())
    return found


def in_order(fills: list[Fill]) -> list[Fill]:
    """By day and time; newest first is turned. `row` then says which of two came first."""
    if fills[0].day > fills[-1].day:
        fills = fills[::-1]
    made = by_time(fills, lambda f: f.day, lambda f: f.at and f.at.replace(tzinfo=None))
    return [replace(f, row=n) for n, f in enumerate(made, 1)]


def _fill(cells: dict[str, str], number: int) -> Fill:
    side = SIDES.get(cells["side"].lower())
    if side is None or not cells["symbol"]:
        raise Unreadable(f"row {number}: the side must be buy or sell, and the symbol be there")
    quantity, price = number_in(cells["quantity"], number), number_in(cells["price"], number)
    charges = number_in(cells["charges"], number) if cells["charges"] else Decimal(0)
    if quantity <= 0 or price <= 0 or charges < 0:
        raise Unreadable(f"row {number}: quantity and price must be above zero")
    day = day_in(cells["day"], number)
    return Fill(
        day, cells["symbol"].upper()[:40], side, quantity, price, charges,
        _moment(cells["at"], day), number, number, bool(cells["charges"]),
    )  # fmt: skip


def charges_beside(document: Document, trades: list[Statement]) -> list[Decimal | None]:
    """The charges in the row of each trade. None where the file has no such column or cell."""
    found: dict[tuple, Decimal | None] = {}
    for table in document.tables:
        place = None
        for number, row in table.rows:
            names = [c.strip().lower() for c in row]
            here = next((names.index(n) for n in NAMES["charges"] if n in names), None)
            if here is not None:
                place = here
            elif place is not None and place < len(row) and row[place].strip():
                try:
                    found[table.page, table.place, number] = abs(number_in(row[place], number))
                except Unreadable:
                    continue
    return [found.get((t.source.page, t.source.place, t.source.row)) for t in trades]


def number_in(text: str, row: int) -> Decimal:
    value = written.number(text)
    if value is None:
        raise Unreadable(f"row {row}: a number cannot be read")
    return value


def day_in(text: str, row: int) -> date:
    for form in DAYS:
        try:
            return datetime.strptime(text[:11].split("T")[0].strip(), form).date()
        except ValueError:
            continue
    raise Unreadable(f"row {row}: the day cannot be read; write it as 2026-01-31")


def _moment(text: str, day: date) -> datetime | None:
    """Some brokers write the time alone, beside the day."""
    try:
        if ":" in text[:3]:
            return datetime.combine(day, time.fromisoformat(text))
        return datetime.fromisoformat(text) if len(text) > 10 else None
    except ValueError:
        return None
