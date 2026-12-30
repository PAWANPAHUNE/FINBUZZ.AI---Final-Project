"""Holdings and trades from a statement, with the cell each one came from.

Nothing is dropped in silence: a row that is not understood comes back with the reason.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict

from finbuzz.files import cells, layouts, units
from finbuzz.files.layouts import GENERIC, Header
from finbuzz.files.private import name_key
from finbuzz.files.reader import Cell, Document, Table
from finbuzz.files.row import Figure, Row, Skip, close, currency_of
from finbuzz.files.units import Unit

AssetClass = Literal[
    "equity", "etf", "mutual_fund", "gold_bond", "government_bond", "bond", "trust", "derivative",
    "other",
]  # fmt: skip
Side = Literal["buy", "sell"]
_ISIN = re.compile(r"\b[A-Z]{2}[0-9A-Z]{9}\d\b")
_G = r"\s{0,3}"
_AS_OF = re.compile(
    rf"\b(?:as\s{{1,3}}(?:on|at|of)|held\s{{1,3}}on){_G}:?{_G}(?:date{_G}:?{_G})?"
    r"(\S{1,20}(?:\s[A-Za-z]{3,9}[ ,]{1,2}\d{4})?)", re.I
)  # fmt: skip
_PERIOD = re.compile(
    r"\d[\w/ -]{6,12}?\s{1,3}to\s{1,3}(\d{1,2}[-/ ][A-Za-z0-9]{2,3}[-/ ]\d{4})", re.I
)
_TRADE_DAY = re.compile(rf"trade date{_G}:?{_G}(\S{{1,20}})", re.I)
_BO = re.compile(rf"\bBO{_G}ID{_G}:{_G}([A-Z0-9]{{16}})\b", re.I)
_DP = re.compile(
    rf"\bDP{_G}ID{_G}:?{_G}(\w{{1,20}})\s{{1,9}}Client{_G}ID{_G}:?{_G}(\w{{1,20}})", re.I
)
_STATEMENT = re.compile(r"holding statement|holdings? as on|statement of holding", re.I)
# "Portfolio Total", "Total Value (Rs)", "Summary". "Total Transport Systems" has other words.
_SUMS = {"total", "totals", "subtotal", "summary", "sum", "aggregate"}
_SUM_WORDS = _SUMS | {
    "grand", "sub", "net", "overall", "portfolio", "page", "scheme", "category", "sector", "asset",
    "gross", "final", "equity", "debt", "fund", "funds", "mutual", "etf", "etfs", "bond", "bonds",
    "stock", "stocks", "share", "shares", "holding", "holdings", "investment", "investments",
    "account", "all", "the", "of", "value", "amount", "quantity", "unit", "units", "cost", "market",
    "current", "invested", "in", "rs", "inr", "combined", "whole", "entire", "security",
    "securities", "scrip", "scrips", "instrument", "instruments", "position", "positions", "item",
    "items", "row", "rows", "number", "no", "nos", "equities", "demat",
}  # fmt: skip
_CARRY_WORDS = _SUM_WORDS | {
    "carried", "carry", "brought", "bring", "forward", "forwarded", "fwd", "over", "down", "to",
    "from", "next", "previous", "prev", "last", "prior", "running", "cumulative", "progressive",
    "balance", "bal", "tot", "pg", "sheet", "on", "this", "c/f",
}  # fmt: skip
_CARRY = ({"carried", "carry", "brought", "bring"}, {"forward", "forwarded", "fwd", "over", "down",
                                                     "page", "pg", "sheet"})  # fmt: skip
_OTHER_PAGE = ({"total", "totals", "sum", "balance"}, {"next", "previous", "prev", "last", "prior"},
               {"page", "pg", "sheet"})  # fmt: skip
_RUNNING = ({"running", "cumulative", "progressive"}, {"total", "totals", "balance", "sum"})
_EVENT = re.compile(
    r"(?:stock |share )?(?:split|bonus|rights?|demerger|merger|amalgamation|buy ?back|dividend|sold"
    r"|sell|sale|redeemed|redemption|delisted|consolidation|spin ?off|closed|exited|matured)"
    r"(?: issue| shares?)?", re.I
)  # fmt: skip
_CENT = Decimal("0.01")
_NEAR = Decimal(1)
_MILLI = Decimal("0.001")
_LINE = 1_000
_LOOK_ROWS = 5_000
_FEE = Decimal("0.02")
"""A broker may count its fee into the amount of a trade."""


class _Row(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    isin: str = ""
    symbol: str = ""
    name: str = ""
    account: str = ""
    source: Cell


class Holding(_Row):
    exchange: str = ""
    quantity: Decimal
    average_cost: Decimal | None = None
    asset_class: AssetClass = "other"
    as_of: date | None = None
    invested: Decimal | None = None
    value: Decimal | None = None
    currency: str = "INR"


class Trade(_Row):
    side: Side
    quantity: Decimal
    price: Decimal | None
    amount: Decimal | None = None
    at: datetime
    exchange: str = ""
    segment: str = ""
    expiry: date | None = None
    trade_id: str = ""
    order_id: str = ""
    note: str = ""
    currency: str = "INR"

    @property
    def key(self) -> tuple:
        """The same trade in two files has the same key."""
        if self.trade_id:
            return (self.exchange, self.at.date(), self.trade_id, self.isin or self.symbol)
        return (
            self.order_id, self.at, self.isin or self.symbol or self.name,
            name_key(self.account), self.side,
            self.quantity, self.price, self.note,
        )  # fmt: skip


class LeftOut(BaseModel):
    """A row that did not become a holding or a trade."""

    model_config = ConfigDict(frozen=True)

    where: str
    why: str
    text: str


class Total(BaseModel):
    """A total that the file states, beside the sum of its rows."""

    model_config = ConfigDict(frozen=True)

    of: Literal["value", "invested", "units", "quantity"]
    stated: Decimal
    counted: Decimal
    where: str
    rows: int = 1
    slack: Decimal = _NEAR
    """How far rounding alone may take the two apart."""

    @property
    def agrees(self) -> bool:
        # Each row was rounded, and so was the total.
        return abs(self.stated - self.counted) <= (
            _MILLI * (self.rows + 1)
            if self.of in ("units", "quantity")
            else max(self.slack, _CENT * self.rows)
        )


class Import(BaseModel):
    model_config = ConfigDict(frozen=True)

    layouts: list[str] = []
    holdings: list[Holding] = []
    trades: list[Trade] = []
    left_out: list[LeftOut] = []
    unread: list[LeftOut] = []
    """Cells of rows that are used, whose own figure is empty."""
    doubts: list[str] = []
    """What the file leaves open, as codes. Each one has its sentence in `notes`."""
    totals: list[Total] = []
    notes: list[str] = []

    @property
    def reconciled(self) -> bool:
        return all(t.agrees for t in self.totals)


@dataclass
class _State:
    """What is known while the tables are read one after the other."""

    header: Header | None = None
    width: int = 0
    above: Unit | None = field(default_factory=Unit)
    account: str = ""
    as_of: date | None = None


@dataclass
class _Sums:
    """Kept as the rows come. Adding them up again at each row took minutes for a long file."""

    rows: int = 0
    quantity: Decimal = Decimal(0)
    value: Decimal = Decimal(0)
    invested: Decimal = Decimal(0)
    currencies: set[str] = field(default_factory=set)

    def add(self, holding: Holding, shown: Decimal) -> None:
        """`shown` is the quantity as the row has it."""
        self.rows += 1
        self.quantity += shown
        self.value += holding.value or 0
        self.invested += holding.invested or 0
        self.currencies.add(holding.currency)


def read(document: Document) -> Import:
    from finbuzz.files import fund_statement

    if fund_statement.fits(document):
        return fund_statement.read(document)
    return _Reader(document).read()


class _Reader:
    def __init__(self, document: Document) -> None:
        self.document = document
        self.state = _State(as_of=_stated_day(document))
        self.names: dict[str, None] = {}
        self.notes: dict[str, None] = dict.fromkeys(document.said())
        self.doubts: dict[str, None] = {}
        self.holdings: list[Holding] = []
        self.trades: list[Trade] = []
        self.left_out: list[LeftOut] = []
        self.unread: list[LeftOut] = []
        self.totals: list[Total] = []
        self.keys: set[tuple] = set()
        self.part = _Sums()
        """The rows under the last header. A total of the sheet counts repeated rows too."""
        self.whole = _Sums()
        self.sheets: dict[tuple, int] = {}
        self.order = _day_order(document)

    def read(self) -> Import:
        before = None
        for table in self.document.tables:
            self._table(table, before)
            before = table
        self._lines()
        if any(code.startswith("hidden_") for code, _ in self.document.notes):
            self.doubts["hidden_cells"] = None
        if any(not x.currency for x in (*self.holdings, *self.trades) if _has_money(x)):
            self._doubt("currency_unknown", "The file does not name the currency of its amounts.")
        if self.holdings and self.state.as_of is None:
            self.notes["The file does not say on which day these holdings were counted."] = None
        return Import(
            layouts=list(self.names), holdings=self.holdings, trades=self.trades,
            left_out=self.left_out, unread=self.unread, doubts=list(self.doubts),
            totals=self.totals, notes=list(self.notes),
        )  # fmt: skip

    def _doubt(self, code: str, said: str) -> None:
        self.doubts[code] = None
        self.notes[said] = None

    # Tables

    def _table(self, table: Table, before: Table | None) -> None:
        state = self.state
        self._account(table.above)
        if not self._goes_on(table, before):
            state.header = None
            state.above = _said_above(table.above.splitlines()[-_ABOVE:])
        self.part, titles = _Sums(), []
        for index, (_, row) in enumerate(table.rows):
            if header := layouts.recognise(row):
                self._start(header, len(row), titles)
                self.part, titles = _Sums(), []
            elif state.header is None:
                titles.append("  ".join(row))
                self._account(titles[-1])
            elif any(row):
                self._row(table, index)
                titles = ["  ".join(row)] if sum(map(bool, row)) == 1 else []
        if state.header is None and len(table.rows) > 1:
            place = f"page {table.page}, {table.place}" if table.place else f"page {table.page}"
            self.left_out.append(LeftOut(
                where=place, why="no known columns for holdings or trades in this table",
                text=" | ".join(table.rows[0][1])[:200],
            ))  # fmt: skip

    def _start(self, header: Header, width: int, titles: list[str]) -> None:
        state = self.state
        if any(units.declared(t) for t in titles):
            state.above = _said_above(titles)
        elif state.header not in (None, header):
            state.above = _for_another(header, state.header, state.above)
        state.header, state.width = header, width
        self.names[header.layout.name] = None
        if header.twice:
            self._doubt("columns_twice", "Two columns have the same name. Neither of them is used.")

    def _goes_on(self, table: Table, before: Table | None) -> bool:
        """A table may go on at the top of the next page without its header."""
        state = self.state
        row = table.rows[0][1]
        if self.document.kind != "pdf" or not before or before.page != table.page - 1:
            return False
        if state.header is None or state.width != len(row):
            return False
        get = Row(table, 0, state.header)
        if "isin" in state.header.columns:
            return bool(_ISIN.search(get.text("isin")))
        return "quantity" in state.header.columns and get.cell("quantity").number is not None

    def _row(self, table: Table, index: int) -> None:
        state = self.state
        assert state.header
        get = Row(table, index, state.header, state.above)
        row = table.rows[index][1]
        try:
            if _is_carried(get):
                raise Skip("a sum carried from or to another page, not a holding")
            if self._is_sum(get):
                self._total(get)
            elif self._has_only_figures(get):
                self._total(get, named=False)
            elif state.header.layout.what == "trades":
                self._add_trade(self._trade(get))
            else:
                self._add_holding(*self._holding(get))
        except Skip as why:
            self.left_out.append(LeftOut(
                where=get.first().where, why=str(why), text=" | ".join(c for c in row if c)[:200]
            ))  # fmt: skip
        else:
            self.unread += [LeftOut(where=c.where, why=w, text=c.text[:80]) for c, w in get.unread]

    def _account(self, text: str) -> None:
        text = text[:_LINE]
        if found := list(_BO.finditer(text)):
            self.state.account = found[-1][1]
        elif found := list(_DP.finditer(text)):
            self.state.account = "".join(found[-1].groups())

    # Totals

    def _is_sum(self, get: Row) -> bool:
        """By its words. When they leave it open, by whether it repeats the sum of the rows."""
        if any(_ISIN.search(c) for c in get):
            return False
        labels = _labels(get)
        words = [w for x in labels for w in x]
        if _names_sum(labels):
            return True
        few = self.part.rows < (1 if set(words) & _SUMS else 2)
        if get.header.layout.what != "holdings" or few:
            return False
        of = [n for n in ("quantity", "value") if n in get.header.columns]
        if len(of) < 2 or any(get.cell(n).number != getattr(self.part, n) for n in of):
            return False
        if set(words) & _SUMS or set(words) <= _SUM_WORDS:
            return True
        # It has a name of its own, so it counts. Only a price says for sure that it is no total.
        if all(cells.is_blank(get.text(n)) for n in ("average_cost", "price")):
            self._doubt("maybe_total", "One holding has the same quantity and value as all rows "
                        "above it together. It counts as a holding. If it is a total, take that "
                        "row out of the file.")  # fmt: skip
        return False

    def _has_only_figures(self, get: Row) -> bool:
        """No name and no price, below two holdings or more: most likely a total without a name."""
        if get.header.layout.what != "holdings" or self.part.rows < 2:
            return False
        filled = {n for n in get.header.columns if not cells.is_blank(get.text(n))}
        if filled & {"average_cost", "price"} or not filled & {"value", "invested"}:
            return False
        return all(cells.is_blank(c) or units.amount(c) is not None for c in get)

    def _total(self, get: Row, *, named: bool = True) -> None:
        if get.header.layout.what == "trades":
            raise Skip("a total of trades, which is not checked")
        rows = self.whole if any(x[:1] == ["grand"] for x in _labels(get)) else self.part
        before = len(self.totals)
        if (count := get.count("quantity")) is not None:
            self._check("quantity", Figure(count, _NEAR, ""), get.cell("quantity"), rows)
        for of in ("value", "invested"):
            stated = get.money(of)
            if stated is None:
                continue
            if len(rows.currencies) > 1:
                raise Skip("a total of more than one currency, which cannot be checked")
            self._check(of, stated, get.cell(of), rows)
        if not named and not all(t.agrees for t in self.totals[before:]):
            self.notes[
                "A row of figures without a name does not add up to the rows above it. It may be a "
                "total, or a holding whose name is missing."
            ] = None

    def _check(self, of: str, stated: Figure, cell: Cell, rows: _Sums) -> None:
        slack = stated.slack * (rows.rows + 1)
        self.totals.append(Total(
            of=of, stated=stated.value, counted=getattr(rows, of), where=cell.where,  # type: ignore[arg-type]
            rows=rows.rows, slack=max(_NEAR, slack),
        ))  # fmt: skip

    # Rows

    def _holding(self, get: Row) -> tuple[Holding, Decimal]:
        who = _who(get)
        if any(_EVENT.fullmatch(c.strip()) for i, c in enumerate(get) if self._tells(get, i)):
            raise Skip("this row tells of an event, not of something that is held")
        shown = get.count("quantity")
        if shown is None:
            raise Skip("the row has no quantity")
        if shown < 0:
            raise Skip("the quantity is below zero")
        invested, value = get.money("invested"), get.money("value")
        quantity = self._whole(get, shown, invested, value)
        cost = get.price("average_cost", quantity, invested)
        price = get.price("price", quantity, value)
        currency = currency_of(
            [cost, invested, price, value], self._known_currency(get, who),
            get.named_money,
        )  # fmt: skip
        if cost and invested and not close(cost, quantity, invested):
            raise Skip("quantity times average price is not the invested value in the file")
        if price and value and not close(price, quantity, value):
            raise Skip("quantity times price is not the value in the file")
        return Holding(
            **who, quantity=quantity,
            average_cost=cost.value if cost else invested.value / quantity if invested else None,
            invested=invested.value if invested else cost.value * quantity if cost else None,
            value=value.value if value else price.value * quantity if price else None,
            asset_class=asset_class(who["isin"], who["name"] or who["symbol"], get.text("segment")),
            account=get.text("account") or self.state.account, as_of=self.state.as_of,
            source=get.cell("quantity"), currency=currency,
            exchange=get.text("exchange").upper(),
        ), shown  # fmt: skip

    @staticmethod
    def _tells(get: Row, column: int) -> bool:
        named = {get.header.columns.get(n) for n in ("name", "symbol", "isin")}
        return column not in named

    def _known_currency(self, get: Row, who: dict[str, str]) -> str:
        """A known Indian broker or depository, or an Indian ISIN, settles it. A guess does not."""
        # Abroad, neither the kind of file nor a line above the table says what a price is in.
        if abroad(get.text("exchange"), who["isin"]):
            return ""
        indian = get.header.layout not in GENERIC.values() or who["isin"].startswith("IN")
        return "INR" if indian else (self.state.above or Unit()).currency

    def _whole(
        self, get: Row, shown: Decimal, invested: Figure | None, value: Figure | None
    ) -> Decimal:
        """With the shares that are pledged, lent or still on their way to the account."""
        quantity = self._with_pledged(get, shown)
        if get.header.says("quantity").startswith("total"):
            outside = Decimal(0)
        else:
            outside = sum((get.count(n) or Decimal(0) for n in ("t1", "pledged")), Decimal(0))
        if quantity == 0 and outside > 0:
            self.notes["Shares that are pledged or on their way (T1) were added where the "
                       "quantity itself is zero."] = None  # fmt: skip
            return outside
        if quantity == 0:
            row = get.table.rows[get.index][1]
            others = [cells.number(row[i]) for i in get.header.other_counts if i < len(row)]
            if any(others):
                raise Skip("the quantity is zero, but another column of the row counts shares")
            raise Skip("the quantity is zero")
        if outside <= 0:
            return quantity
        fits = [
            q for q in (quantity, quantity + outside)
            if any(
                price and total and not price.scales and close(price, q, total)
                for price, total in (
                    (get.money("average_cost"), invested), (get.money("price"), value))
            )
        ]  # fmt: skip
        if len(fits) != 1:
            raise Skip("the file does not say whether the pledged or T1 shares are part of the "
                       "quantity")  # fmt: skip
        return fits[0]

    def _with_pledged(self, get: Row, free: Decimal) -> Decimal:
        """Pledged shares still belong to the holder. The stated profit shows what is counted."""
        pledged = sum((get.count(n) or Decimal(0) for n in ("margin", "loan")), Decimal(0))
        if not pledged or get.header.says("quantity").startswith("total"):
            return free
        cost, price, gain = (get.money(n) for n in ("average_cost", "price", "gain"))
        if cost and price and gain:
            for quantity in (free + pledged, free):
                off = abs((price.value - cost.value) * quantity - gain.value)
                if quantity and off <= max(_NEAR, quantity * _CENT):
                    return quantity
        self.notes["Pledged shares were added to the free ones. Check these quantities."] = None
        return free + pledged

    def _trade(self, get: Row) -> Trade:
        status = get.text("status").lower()
        if status and status not in ("executed", "complete", "completed", "traded"):
            raise Skip("the order was not carried out")
        who = _who(get)
        side = _side(get.text("side"))
        quantity = abs(get.count("quantity") or Decimal(0))
        if not quantity:
            raise Skip("the row has no quantity")
        amount = get.money("amount")
        one_side = "buy_price" if side == "buy" else "sell_price"
        price = get.price("price", quantity, amount) or get.price(one_side, quantity, amount)
        said = get.named_money
        currency = currency_of([price, amount], self._known_currency(get, who), said)
        if price is None and amount is None:
            raise Skip("the row has no price")
        if price and amount and not close(price, quantity, _positive(amount), _FEE):
            raise Skip("quantity times price is not the amount in the file")
        return Trade(
            **who, side=side, quantity=quantity,
            price=price.value if price else abs(amount.value) / quantity,  # type: ignore[union-attr]
            amount=amount.value if amount else price.value * quantity,  # type: ignore[union-attr]
            at=self._when(get), currency=currency,
            exchange=get.text("exchange").upper(), segment=get.text("segment"),
            expiry=cells.day(get.text("expiry")), trade_id=get.text("trade_id"),
            order_id=get.text("order_id"), account=get.text("account") or self.state.account,
            source=get.cell("quantity"),
        )  # fmt: skip

    def _when(self, get: Row) -> datetime:
        text, clock = get.text("day"), get.text("clock")
        order = cells.order([text]) if self.order != "both" else "both"
        numeric = bool(re.match(r"\d{1,2}[-/. ]\d{1,2}[-/. ]", text))
        if self.order == "both" and numeric:
            raise Skip("the file writes its days in two orders, so this one is not certain")
        if self.order == "month" and numeric:
            self.notes["The days were read with the month first, because at least one of them has "
                       "no other reading."] = None  # fmt: skip
        elif order == "unsaid" and self.order == "unsaid" and not self._order_is_known(get):
            self._doubt("date_order", "The file does not show whether the day or the month comes "
                        "first. Its days were read with the day first.")  # fmt: skip
        at = cells.moment(text, month_first=self.order == "month")
        if at is None and "day" not in get.header.columns:
            at = _in_text(self.document, _TRADE_DAY)
        if at is None:
            raise Skip("the day of the trade could not be read")
        if at.time() == datetime.min.time() and clock:
            exact = cells.moment(clock) or cells.moment(f"{at.date()} {clock}")
            if exact and exact.date() == at.date():
                return exact
        return at

    @staticmethod
    def _order_is_known(get: Row) -> bool:
        layout = get.header.layout
        return layout.day_order_known and layout not in GENERIC.values()

    def _add_holding(self, holding: Holding, shown: Decimal) -> None:
        """Some brokers add a sheet that repeats the holdings of the others."""
        self.part.add(holding, shown)
        page = holding.source.page
        who = holding.isin or holding.symbol or holding.name
        key = (who, holding.quantity, holding.average_cost, name_key(holding.account))
        if self.document.kind == "xlsx" and self.sheets.setdefault(key, page) != page:
            raise Skip("the same holding is on another sheet")
        self.holdings.append(holding)
        self.whole.add(holding, shown)

    def _add_trade(self, trade: Trade) -> None:
        if trade.trade_id and trade.key in self.keys:
            raise Skip("the same trade is already in this file")
        self.keys.add(trade.key)
        self.trades.append(trade)

    # A demat statement whose tables have no lines

    def _lines(self) -> None:
        if self.document.kind not in ("pdf", "image", "text") or self.holdings or self.trades:
            return
        lines = [
            (page.number, n, line[:_LINE])
            for page in self.document.pages
            for n, line in enumerate(page.text.splitlines(), 1)
        ]
        if not any(_STATEMENT.search(line) for _, _, line in lines):
            return
        said = [u for _, _, line in lines for u in units.declared(line)]
        in_rupees = all(not u.times and u.currency in ("", "INR") for u in said)
        for number, n, line in lines:
            self._account(line)
            words = line.split()
            if len(words) > 1 and _ISIN.fullmatch(words[0]) and not words[1][0].isdigit():
                cell = Cell(text=line, page=number, place="text", row=n, column=1)
                self._line(words, cell, in_rupees)

    def _line(self, words: list[str], cell: Cell, in_rupees: bool) -> None:
        """ISIN, name, quantity, any other figures, price and value."""
        self.names["Demat statement without table lines"] = None
        at = len(words)
        while at > 2 and (cells.number(words[at - 1]) is not None or words[at - 1] in _DASHES):
            at -= 1
        numbers = [cells.number(w) or Decimal(0) for w in words[at:]]
        why = "" if in_rupees else "the statement names another currency or scale than rupees"
        if not why and (
            len(numbers) < 3 or numbers[0] <= 0
            or not close(Figure(numbers[-2], _CENT, ""), numbers[0], Figure(numbers[-1], _CENT, ""))
        ):  # fmt: skip
            why = "the numbers in this line do not fit together"
        if why:
            self.left_out.append(LeftOut(where=cell.where, why=why, text=cell.text[:200]))
            return
        isin, name = words[0] if is_isin(words[0]) else "", " ".join(words[1:at])
        self.holdings.append(Holding(
            isin=isin, name=name, quantity=numbers[0], value=numbers[-1], source=cell,
            asset_class=asset_class(isin, name), account=self.state.account, as_of=self.state.as_of,
        ))  # fmt: skip


_ABOVE = 3
_DASHES = ("-", "--")


def _said_above(lines: list[str]) -> Unit | None:
    """The lines right above the header of a table, the nearest one that declares something."""
    for line in reversed(lines):
        if found := units.declared(line[:_LINE]):
            return units.agreed(found)
    return Unit()


def _for_another(header: Header, before: Header, above: Unit | None) -> Unit | None:
    """What stood above one table, for another one below it that has no such line of its own.
    Whether a scale was meant for it too is not known, unless its columns name their currency."""
    if above is None or not above.times:
        return above
    names, named = (any(u and u.currency for u in h.units.values()) for h in (header, before))
    return Unit(above.currency) if names and not named else None


def _positive(figure: Figure) -> Figure:
    return Figure(abs(figure.value), figure.slack, figure.currency)


def _has_money(row: Holding | Trade) -> bool:
    if isinstance(row, Trade):
        return True
    return any(x is not None for x in (row.average_cost, row.invested, row.value))


def _day_order(document: Document) -> str:
    """One program writes a file, so all its days have one order."""
    return cells.order(
        c for t in document.tables for _, row in t.rows[:_LOOK_ROWS] for c in row
        if 8 <= len(c) <= 40 and c[0].isdigit()
    )  # fmt: skip


def _said(text: str) -> list[str]:
    """The bare words of a label: without case, marks, numbers and what names a currency or scale.
    Every rule on what a row calls itself reads these."""
    text = unicodedata.normalize("NFKC", text[:200])
    text = units.without(text, header=True).lower()
    text = re.sub(r"\b([cb])(?:\s?[./\\-]\s?|\s)(?:f|fwd|forward)\b|\b([cb])/[od]\b", " c/f ", text)
    text = re.sub(r"\b(carried|brought)(?=forward|over|down)", r"\1 ", text)
    text = re.sub(r"\bsub[ -]+(?=total)", "sub", text)
    return re.findall(r"c/f|[a-z]+", text)


def _labels(get: Row) -> list[list[str]]:
    """What each cell that names the row says. Another cell counts only where none of them does."""
    named = [get.text("name"), get.text("symbol")]
    cells_ = [c for c in named if re.search("[A-Za-z]", c)]
    cells_ = cells_ or [c for c in get if re.search("[A-Za-z]", c)][:1]
    return [_said(_core(c)) for c in cells_]


_BRACKETED = re.compile(r"\([^()]{0,200}\)?|\[[^\[\]]{0,200}\]?|\{[^{}]{0,200}\}?")
_TRAILS = re.compile(r"\s[-–—]+\s*|(?<![-–—])[-–—]+\s|[:;|,]")
_STARTS_CARRIED = re.compile(
    rf"\A(?:(?:{'|'.join(sorted(_SUM_WORDS | {'balance', 'bal', 'tot'}))}) )*"
    r"(?:(?:carried|brought) (?:forward|fwd|over|down)|c/f)\b"
)


def _core(label: str) -> str:
    """What a row calls itself, without what stands in brackets or trails after it."""
    bare = _BRACKETED.sub(" ", label[:200])
    return next((p for p in _TRAILS.split(bare) if re.search("[A-Za-z]", p)), label)


def _names_sum(labels: list[list[str]]) -> bool:
    """All its words are those of a total. Or one cell says only that, and no other cell has a name
    that begins with the same word: TOTAL is also the symbol of Total Transport Systems."""

    def only(words: Sequence[str]) -> bool:
        return set(words) <= _SUM_WORDS and bool(set(words) & _SUMS)

    if only([w for words in labels for w in words]):
        return True
    return any(
        only(words) and not any(o[:1] == words[:1] for o in labels if o is not words)
        for words in labels
    )


def _is_carried(get: Row) -> bool:
    if any(_ISIN.search(c) for c in get):
        return False
    labels = _labels(get)
    return any(_carries(words) for words in (*labels, [w for x in reversed(labels) for w in x]))


def _carries(words: Sequence[str]) -> bool:
    # What follows "carried forward" only says of what.
    if _STARTS_CARRIED.match(" ".join(words)):
        return True
    said = set(words)
    if not said <= _CARRY_WORDS:
        return False
    ways = (_CARRY, _OTHER_PAGE, _RUNNING)
    return bool("c/f" in said) or any(all(said & part for part in way) for way in ways)


def _who(get: Row) -> dict[str, str]:
    isin = next(
        (m[0] for t in (get.text("isin"), *get) if (m := _ISIN.search(t)) and is_isin(m[0])), ""
    )
    symbol, name = _symbol(get.text("symbol")), get.text("name")
    # NSDL prints the symbol below the ISIN in one cell.
    beside = get.text("isin").replace(isin, "").strip(" /") if isin else ""
    if not symbol and re.fullmatch(r"[A-Z0-9&.-]{1,20}", beside):
        symbol = _symbol(beside)
    if not isin and _ISIN.fullmatch(get.text("isin")):
        raise Skip("the ISIN has a wrong check digit")
    if not (isin or symbol or name):
        raise Skip("the row names no security")
    return {"isin": isin, "symbol": symbol, "name": name}


def _symbol(text: str) -> str:
    text = re.sub(r"^(?:NSE|BSE)\s{0,3}[:_]\s{0,3}", "", text.strip().upper())
    return re.sub(r"(?:-EQ|\.NSE|\.BSE|\.NS|\.BO)$", "", text)


def _side(text: str) -> Side:
    word = text.strip().lower()
    if word in ("b", "buy", "bought", "purchase"):
        return "buy"
    if word in ("s", "sell", "sold", "sale", "redemption"):
        return "sell"
    raise Skip("the row does not say buy or sell")


def _stated_day(document: Document) -> date | None:
    found = _in_text(document, _AS_OF) or _in_text(document, _PERIOD)
    return found and found.date()


def _in_text(document: Document, pattern: re.Pattern) -> datetime | None:
    texts = [p.text for p in document.pages]
    texts += ["  ".join(row) for t in document.tables for _, row in t.rows[:20]]
    for text in texts:
        for m in pattern.finditer(text):
            said = m[1].strip(" .,;()")
            # 03/31/2026 has only one reading.
            if at := cells.moment(said) or cells.moment(said, month_first=True):
                return at
    return None


ABROAD = {"NYSE", "NASDAQ", "AMEX", "ARCA", "NYSEARCA", "NYSE ARCA", "BATS", "CBOE", "LSE"}


_HOME = re.compile(
    r"\A(?:X?NSE|X?BSE|XBOM|MCX|NCDEX|MSEI|NFO|BFO|CDS|BCD|NATIONAL STOCK|BOMBAY|MULTI ?COMMODITY|"
    r"INDIA|EQ\b|CM\b|N\.?/?A\.?\Z|-*\Z)"
)


def abroad(exchange: str, isin: str) -> bool:
    """Bought outside India: any exchange that is not one of India, or a foreign ISIN. Unnamed
    prices of such a trade are not taken for rupees."""
    return not _HOME.match(exchange.strip().upper()) or bool(isin) and not isin.startswith("IN")


def is_isin(text: str) -> bool:
    """The last digit is worked out from the others, so most typing errors show."""
    if not re.fullmatch(r"[A-Z]{2}[0-9A-Z]{9}\d", text):
        return False
    digits = "".join(str(int(c, 36)) for c in text)
    total = 0
    for i, digit in enumerate(reversed(digits)):
        n = int(digit) * (1 + i % 2)
        total += n // 10 + n % 10
    return total % 10 == 0


def asset_class(isin: str, name: str, segment: str = "") -> AssetClass:
    words = name.upper()
    if segment.upper() in ("FO", "FNO", "F&O", "NFO", "BFO", "COM", "CDS", "MCX", "DERIVATIVES"):
        return "derivative"
    if re.search(r"\bETF\b|BEES\b|EXCHANGE TRADED", words):
        return "etf"
    if isin.startswith("INF") or re.search(
        r"\bMUTUAL FUND\b|\b(DIRECT|REGULAR)\b.{0,99}\b(GROWTH|IDCW)\b", words
    ):
        return "mutual_fund"
    if re.search(r"\bSGB|GOLD BOND", words):
        return "gold_bond"
    if re.search(
        r"\bREIT\b|\bINVIT\b|INFRASTRUCTURE INVESTMENT TRUST|REAL ESTATE INVESTMENT", words
    ):
        return "trust"
    if re.match(r"IN\d", isin) and not isin.startswith("IN9"):
        return "government_bond"
    if isin.startswith(("INE", "IN9")):
        # The eighth and ninth characters say what kind of paper it is.
        return {"01": "equity", "07": "bond", "08": "bond"}.get(isin[7:9], "other")  # type: ignore[return-value]
    return "other"
