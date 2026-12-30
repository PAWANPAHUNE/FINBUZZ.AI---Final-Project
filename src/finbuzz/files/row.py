"""One row of a statement, read through the header of its table.

Every figure comes with its currency and its scale. What the file leaves open is said, not guessed.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from decimal import Decimal

from finbuzz.files import cells, units
from finbuzz.files.layouts import Header, names_price_money
from finbuzz.files.reader import Cell, Table
from finbuzz.files.units import Unit

NEAR = Decimal(1)
CENT = Decimal("0.01")
_SLACK = Decimal("0.0005")
_PRICES = {"average_cost", "price", "buy_price", "sell_price"}
UNREAD = "this cell could not be read, so its figure is empty"
NO_SCALE = "the scale of this price is not stated, so its figure is empty"
OWN_MONEY = (
    "the cell names its money but not the scale that the table states, so its figure is empty"
)


class Skip(Exception):
    """Why this row is not used, in fixed words."""


@dataclass(frozen=True)
class Figure:
    value: Decimal
    """In single rupees or dollars."""
    slack: Decimal
    """Half of the last place that the file shows."""
    currency: str
    scales: tuple[Decimal, ...] = ()
    """A scale stands above the table, and it is not sure that it is meant for a price as well."""


@dataclass
class Row:
    table: Table
    index: int
    header: Header
    above: Unit | None = field(default_factory=Unit)
    """What stands above the table for all of its columns. None when it says two things."""
    unread: list[tuple[Cell, str]] = field(default_factory=list)

    def cell(self, name: str) -> Cell:
        return self.table.cell(self.index, self.header.columns[name])

    def text(self, name: str) -> str:
        return self.cell(name).text if name in self.header.columns else ""

    @property
    def named_money(self) -> str:
        """The currency of the price, as the columns of money name it. "" when they name none.
        Rupees count only beside a column of the price that names money: alone in another one they
        may only be what was paid."""
        said = self._money_said()
        if len(set(said.values())) > 1:
            raise Skip("the row has more than one currency or scale")
        if set(said.values()) == {"INR"} and not any(
            names_price_money(self.header.named[i]) for i in said
        ):
            return ""
        return next(iter(said.values()), "")

    def _money_said(self) -> dict[int, str]:
        row = self.table.rows[self.index][1]
        return {i: code for i in self.header.money if i < len(row) and (code := units.code(row[i]))}

    def first(self) -> Cell:
        row = self.table.rows[self.index][1]
        return self.table.cell(self.index, next(i for i, c in enumerate(row) if c))

    def __iter__(self) -> Iterator[str]:
        return iter(self.table.rows[self.index][1])

    def count(self, name: str) -> Decimal | None:
        """A number of shares or units."""
        if name not in self.header.columns or cells.is_blank(self.text(name)):
            return None
        found = units.amount(self.text(name))
        said = self.header.units[name]
        if found is None or found.percent or found.unit.currency or said is None or said.currency:
            raise Skip(f"the {name} could not be read" if name == "quantity" else UNREAD)
        return found.value * (found.unit if found.unit.times else said).factor

    def money(self, name: str) -> Figure | None:
        if name not in self.header.columns or cells.is_blank(self.text(name)):
            return None
        cell = self.cell(name)
        found = units.amount(cell.text)
        said = self.header.units[name]
        if found is None or found.percent or said is None:
            self.unread.append((cell, UNREAD))
            return None
        unit = units.agreed([found.unit, said])
        if unit is None:
            raise Skip("the row has more than one currency or scale")
        if self.above is None and not unit.times:
            self.unread.append((cell, UNREAD))
            return None
        above = self.above or Unit()
        times = unit.times or above.times
        # "INR 5000" below "Rs in lakhs" may be five thousand or fifty crore. A price is settled by
        # its total.
        # So may 5000 beside a column that says INR, unless the head of its own column says lakhs.
        alone = found.unit.currency or (self._money_said() and not said.times)
        if times and alone and not found.unit.times and name not in _PRICES:
            self.unread.append((cell, OWN_MONEY))
            return None
        # The nearest word counts: a dollar column in a table of rupees is in dollars.
        currency = unit.money or above.money
        factor = Unit(times=times).factor
        slack = Decimal(1).scaleb(found.value.as_tuple().exponent) / 2  # type: ignore[arg-type]
        if name in _PRICES and times and not unit.times:
            return Figure(found.value, slack, currency, (Decimal(1), factor))
        return Figure(found.value * factor, slack * factor if times else CENT / 2, currency)

    def price(self, name: str, quantity: Decimal, total: Figure | None) -> Figure | None:
        """A price whose scale is open is settled by the total, or it is left empty."""
        found = self.money(name)
        if found is None or not found.scales:
            return found
        ways = [
            Figure(found.value * s, found.slack * s if s > 1 else CENT / 2, found.currency)
            for s in found.scales
        ]
        if total is None:
            self.unread.append((self.cell(name), NO_SCALE))
            return None
        fits = [w for w in ways if close(w, quantity, total)]
        return fits[0] if len(fits) == 1 else ways[0]


def close(price: Figure, quantity: Decimal, total: Figure, more: Decimal = _SLACK) -> bool:
    """A price shown with two places may be off by half a paisa for each share."""
    rounded = abs(quantity) * max(CENT, price.slack)
    slack = max(NEAR, rounded, total.slack, abs(total.value) * more)
    return abs(price.value * quantity - total.value) <= slack


def currency_of(figures: list[Figure | None], known: str, said: str = "") -> str:
    """The one currency of a row. `said` is what its own column of currencies says, `known` what
    the kind of file or the ISIN says."""
    if said and said not in units.CURRENCIES:
        raise Skip("the currency of this row could not be read")
    found = ({f.currency for f in figures if f} | {said}) - {""}
    if len(found) > 1:
        raise Skip("the row has more than one currency or scale")
    return next(iter(found), known)
