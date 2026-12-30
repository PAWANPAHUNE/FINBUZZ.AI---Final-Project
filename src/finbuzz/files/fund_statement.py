"""The consolidated account statement of mutual funds from CAMS and KFintech.

It has no table lines, so it is read line by line. The shapes come from the public parser
codereverser/casparser. They have not been tried on a statement of a real person.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

from finbuzz.files import cells
from finbuzz.files.holdings import (
    Holding,
    Import,
    LeftOut,
    Total,
    Trade,
    asset_class,
    is_isin,
)  # fmt: skip
from finbuzz.files.reader import Cell, Document

_N = r"\(?-?[\d,]{0,20}\.?\d{1,12}\)?"
_G = r"\s{0,3}"
_DAY = r"\d{1,2}-[A-Za-z]{3}-\d{4}"
_FOLIO = re.compile(rf"Folio\s{{1,3}}No{_G}:{_G}(\d{{1,20}}(?:{_G}/{_G}\d{{1,9}})?)", re.I)
_ISIN = re.compile(rf"\bISIN{_G}:{_G}(INF[0-9A-Z]{{8}}\d)", re.I)
_OPEN = re.compile(rf"Opening\s{{1,3}}Unit\s{{1,3}}Balance{_G}:?{_G}({_N})", re.I)
_CLOSE = re.compile(rf"Closing\s{{1,3}}Unit\s{{1,3}}Balance{_G}:?{_G}({_N})", re.I)
_NAV = re.compile(rf"NAV\s{{1,3}}on\s{{1,3}}({_DAY}){_G}:{_G}INR{_G}({_N})", re.I)
_COST = re.compile(rf"Total\s{{1,3}}Cost\s{{1,3}}Value{_G}:?{_G}(?:INR{_G})?({_N})", re.I)
_VALUE = re.compile(
    rf"(?:Valuation|Market\s{{1,3}}Value)\s{{1,3}}on\s{{1,3}}({_DAY}){_G}:{_G}INR{_G}({_N})", re.I
)
_FUND = re.compile(r"INF[0-9A-Z]{8}\d", re.I)
_PREFIX = re.compile(r"^[A-Z0-9]{2,12}-")
# A scheme starts with its code. The letter keeps out days such as 05-Apr-2025.
_CODE = re.compile(r"(?=[A-Z0-9]{0,11}[A-Z])[A-Z0-9]{2,12}-\S")
_HEAD_LINES = 4
_LONGEST = 1_000


@dataclass(frozen=True)
class _Move:
    """Day, words, amount, units, price and balance in one line."""

    day: str
    what: str
    figures: tuple[Decimal, ...]

    @classmethod
    def of(cls, text: str) -> _Move | None:
        words = text.split()
        figures = tuple(n for w in words[-4:] if (n := cells.number(w)) is not None)
        if len(words) < 6 or len(figures) < 4 or not re.fullmatch(_DAY, words[0]):
            return None
        return cls(words[0], " ".join(words[1:-4]), figures)


@dataclass(frozen=True)
class _Short:
    """Folio, ISIN, scheme, cost, units, day, price, value and registrar in one line."""

    folio: str
    isin: str
    name: str
    cost: Decimal | None
    units: Decimal | None
    day: str
    value: Decimal | None

    @classmethod
    def of(cls, text: str) -> _Short | None:
        words = text.split()
        at = next((i for i, w in enumerate(words[:6]) if _FUND.fullmatch(w)), 0)
        if not at or len(words) < at + 8 or words[-1].upper() not in ("CAMS", "KFINTECH", "KFIN"):
            return None
        cost, units, day, price, value = words[-6:-1]
        folio = " ".join(words[:at])
        if not re.fullmatch(_DAY, day) or not re.fullmatch(r"[\d /]{1,40}", folio):
            return None
        figures = [cells.number(x) for x in (cost, units, price, value)]
        if None in figures:
            return None
        name = " ".join(words[at + 1 : -6])
        return cls(folio, words[at], name, figures[0], figures[1], day, figures[3])


def _total(text: str) -> tuple[Decimal, Decimal] | None:
    words = text.split()
    if [w.lower() for w in words[:-2]] not in (["total"], ["grand", "total"]):
        return None
    cost, value = (cells.number(w) for w in words[-2:])
    return None if cost is None or value is None else (cost, value)


_WHOSE = "the fund of this line is not known"


def _checked(isin: str) -> str:
    return isin if is_isin(isin) else ""


def fits(document: Document) -> bool:
    text = "\n".join(p.text for p in document.pages)
    if document.kind not in ("pdf", "text", "image") or not re.search(r"CAMS|KFIN", text):
        return False
    return bool(_CLOSE.search(text) or any(_Short.of(x[:_LONGEST]) for x in text.splitlines()))


@dataclass
class _Scheme:
    isin: str = ""
    name: str = ""
    folio: str = ""
    opening: Decimal | None = None
    moved: Decimal = Decimal(0)
    moves: int = 0


@dataclass
class _Statement:
    scheme: _Scheme = field(default_factory=_Scheme)
    head: list[str] = field(default_factory=list)
    """The lines of a scheme header so far, when it goes over more than one."""
    holdings: list[Holding] = field(default_factory=list)
    trades: list[Trade] = field(default_factory=list)
    left_out: list[LeftOut] = field(default_factory=list)
    totals: list[Total] = field(default_factory=list)
    sums: dict[str, tuple[Decimal, int]] = field(
        default_factory=lambda: {"invested": (Decimal(0), 0), "value": (Decimal(0), 0)}
    )
    """The sum of the holdings so far, and how many have such a figure."""

    def skip(self, cell: Cell, why: str) -> None:
        self.left_out.append(LeftOut(where=cell.where, why=why, text=cell.text[:200]))

    def line(self, text: str, cell: Cell) -> None:
        if _CODE.match(text):
            self.head = []
        if (_CODE.match(text) or self.head) and len(self.head) < _HEAD_LINES:
            self.head.append(text)
        else:
            self.head = []
        header = " ".join(self.head) or text
        if m := _FOLIO.search(text):
            self.scheme = _Scheme(folio=" ".join(m[1].split()))
        elif short := _Short.of(text):
            self._short(short, cell)
        elif (m := _ISIN.search(header)) and header[: m.start()].strip(" -"):
            self.head = []
            name = _PREFIX.sub("", header[: m.start()]).strip(" -")
            self.scheme = _Scheme(m[1].upper(), name, self.scheme.folio)
        elif m := _OPEN.search(text):
            self.scheme.opening = cells.number(m[1])
        elif m := _CLOSE.search(text):
            self._close(cells.number(m[1]), text, cell)
        elif move := _Move.of(text):
            self._move(move, cell)
        elif self.scheme.name and re.match(rf"{_DAY}\s", text):
            self.skip(cell, "a line of the statement that moves no units")
        elif self.holdings and (total := _total(text)):
            self._sum(total, cell)

    def _move(self, move: _Move, cell: Cell) -> None:
        day = cells.moment(move.day)
        if not self._is_known(cell):
            return
        amount, units, price, _ = move.figures
        if day is None or not units:
            self.skip(cell, "this line could not be read")
            return
        self.scheme.moved += units
        self.scheme.moves += 1
        self.trades.append(Trade(
            isin=_checked(self.scheme.isin), name=self.scheme.name, account=self.scheme.folio,
            side="buy" if units > 0 else "sell", quantity=abs(units), price=price,
            amount=abs(amount), at=day, segment="MF", note=move.what, source=cell,
        ))  # fmt: skip

    def _close(self, units: Decimal | None, text: str, cell: Cell) -> None:
        scheme = self.scheme
        # What follows belongs to another scheme, whether or not its header is understood.
        self.scheme = _Scheme(folio=scheme.folio)
        if not (scheme.isin or scheme.name):
            self.skip(cell, _WHOSE)
            return
        if units is None:
            self.skip(cell, "this line could not be read")
            return
        if scheme.opening is not None:
            self.totals.append(Total(
                of="units", stated=units, counted=scheme.opening + scheme.moved, where=cell.where,
                rows=scheme.moves,
            ))  # fmt: skip
        if units == 0:
            self.skip(cell, "the quantity is zero")
            return
        cost, value, nav = _COST.search(text), _VALUE.search(text), _NAV.search(text)
        self._add(
            scheme, cell, units, cost and cells.number(cost[1]), value and cells.number(value[2]),
            (value or nav) and (value or nav)[1],
        )  # fmt: skip

    def _short(self, short: _Short, cell: Cell) -> None:
        name = _PREFIX.sub("", short.name).strip(" -")
        if not short.units:
            self.skip(cell, "the quantity is zero")
            return
        scheme = _Scheme(short.isin.upper(), name, short.folio)
        self._add(scheme, cell, short.units, short.cost, short.value, short.day)

    def _is_known(self, cell: Cell) -> bool:
        if self.scheme.isin or self.scheme.name:
            return True
        self.skip(cell, _WHOSE)
        return False

    def _add(
        self, scheme: _Scheme, cell: Cell, units: Decimal, cost: Decimal | None,
        value: Decimal | None, day: str | None,
    ) -> None:  # fmt: skip
        self.holdings.append(Holding(
            isin=_checked(scheme.isin), name=scheme.name, account=scheme.folio, quantity=units,
            invested=cost, average_cost=cost / units if cost is not None else None, value=value,
            as_of=cells.day(day or ""), source=cell,
            asset_class="etf" if asset_class("", scheme.name) == "etf" else "mutual_fund",
        ))  # fmt: skip
        for of, figure in (("invested", cost), ("value", value)):
            if figure is not None:
                total, rows = self.sums[of]
                self.sums[of] = total + figure, rows + 1

    def _sum(self, total: tuple[Decimal, Decimal], cell: Cell) -> None:
        for of, stated in zip(("invested", "value"), total, strict=True):
            counted, rows = self.sums[of]
            self.totals.append(
                Total(of=of, stated=stated, counted=counted, where=cell.where, rows=rows)
            )


def read(document: Document) -> Import:
    statement = _Statement()
    for page in document.pages:
        for n, line in enumerate(page.text.splitlines(), 1):
            if text := " ".join(line[:_LONGEST].split()):
                cell = Cell(text=text, page=page.number, place="text", row=n, column=1)
                statement.line(text, cell)
    kind = "with transactions" if statement.trades else "summary"
    return Import(
        layouts=[f"CAMS and KFintech statement, {kind}"], holdings=statement.holdings,
        trades=statement.trades, left_out=statement.left_out, totals=statement.totals,
        notes=document.said(),
    )  # fmt: skip
