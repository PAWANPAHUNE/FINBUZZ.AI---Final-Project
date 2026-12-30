"""One share on one day, with what a measure may ask of it. What is not known is never zero."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta

import pandas as pd

from finbuzz.data.contracts import Action, Bar, Bars, DataGap, Instrument
from finbuzz.services.kit import CannotDo, Context
from finbuzz.services.priced import corrected
from finbuzz.services.research import reports
from finbuzz.services.research.business import SAID, by_index
from finbuzz.services.screens import earnings
from finbuzz.services.screens.strength import BENCHMARK

YEAR = 252
SAME_AGAIN = 330
"""Days after which a dividend is taken as the next one of the same kind."""
CRORE = 10**7


class Unknown(Exception):
    """The measure cannot be worked out. The text says what is missing."""


@dataclass
class Share:
    symbol: str
    market: str
    bars: Bars
    ctx: Context = field(repr=False)
    shared: dict = field(default_factory=dict, repr=False)
    """What all shares of one screen use together, such as the prices of the index."""
    _held: dict = field(default_factory=dict, repr=False)

    @property
    def price(self) -> float:
        return self.bars.last.close

    @property
    def day(self) -> date:
        return self.bars.last.day

    def _once[T](self, held: dict, name: str, ask: Callable[[], T]) -> T:
        """Asked for once, and only when a measure needs it. A gap is kept as well."""
        if name not in held:
            try:
                held[name] = ask()
            except (DataGap, CannotDo) as gap:
                held[name] = Unknown(str(getattr(gap, "reason", gap)))
        if isinstance(held[name], Unknown):
            raise Unknown(str(held[name]))
        return held[name]

    @property
    def reports(self) -> reports.Reports:
        asked = reports.CompanyInput(symbol=self.symbol, market=self.market, known_on=self.day)
        held = self._once(self._held, "reports", lambda: self._priced(asked))
        if held.old:
            raise Unknown(f"its newest report is of {held.ends[-1]:%b %Y}")
        return held

    def _priced(self, asked: reports.CompanyInput) -> reports.Reports:
        """In the currency of the price. Without a rate they stay as they are, which is enough for
        every measure that needs no price."""
        held = reports.load(self.ctx, asked)
        try:
            made = reports.in_money(self.ctx, held, self.bars.currency)
        except (DataGap, CannotDo):
            return held
        if made is not held:
            self.shared.setdefault("turned", {})[self.symbol] = made.notes[-1]
        return made

    def figure(self, name: str, back: int = 0) -> float:
        year = self.reports.back(back)
        if name not in year:
            when = {0: "", 1: " of the year before"}.get(back, f" of {back} years before")
            raise Unknown(f"no {name.replace('_', ' ')}{when}")
        return year[name]

    def quarter(self, name: str, back: int = 0) -> float:
        """Of the newest quarter, or of one before it, for the same share all along."""
        found = self._once(self._held, "quarters", lambda: earnings.statements(
            self.ctx, self.symbol, self.market, self.day, ("quarter",)))["quarter"]  # fmt: skip
        return found[back][name]

    @property
    def about(self) -> Instrument:
        return self._once(self._held, "company",
                          lambda: self.ctx.data.instrument(self.symbol, self.market))  # fmt: skip

    @property
    def business(self) -> tuple[str, str]:
        """Sector and industry."""
        who = self.about
        if who.sector or who.industry:
            return who.sector, who.industry
        if self.market == "IN":
            if "by_index" not in self.shared:
                self.shared["by_index"] = by_index(self.ctx, self.day)
            if found := self.shared["by_index"].get(self.symbol):
                self.shared["used_index"] = True
                return found
        raise Unknown("no source names it, and the share is in no Nifty sector index")

    @staticmethod
    def said(shared: dict) -> list[str]:
        """What to say about accounts in another currency than the price, and about a business
        that only an index names."""
        return [
            *([SAID] if shared.get("used_index") else []),
            *([f"For some of these shares: {shared['taken']}"] if "taken" in shared else []),
            *[f"{symbol}: {said}" for symbol, said in shared.get("turned", {}).items()][:5],
        ]

    def no_finance(self, what: str) -> None:
        held = self.reports
        if held.finance:
            raise Unknown(f"{what} means something else for a finance company, and "
                          f"{held.why_finance}")  # fmt: skip
        if held.taken:
            self.shared["taken"] = held.taken[0]

    def last(self, sessions: int, least: int = 0) -> list[Bar]:
        if len(self.bars.rows) < (least or sessions):
            raise Unknown(f"only {len(self.bars.rows)} days of prices")
        return list(self.bars.rows[-sessions:])

    def before(self, sessions: int) -> float:
        return self.last(sessions + 1)[0].close

    def market_value(self) -> float:
        held = self.reports
        if held.currency and held.currency != self.bars.currency:
            raise Unknown(f"its accounts are in {held.currency}")
        if (shares := self.figure("shares")) <= 0:
            raise Unknown("no shares")
        return self.price * shares

    def whole_value(self) -> float:
        """The price of all shares and the debt, less the cash that is there."""
        self.no_finance("debt")
        return self.market_value() + self.figure("total_debt") - self.figure("cash")

    def dividends(self, years_back: int = 0) -> float:
        """Paid in 365 days, for one share as it is now. A dividend that went out about a year
        before the newest one is the same yearly dividend, a little later the year before."""
        until = self.day - timedelta(365 * years_back)
        actions: list[Action] = self._once(self._held, "actions", lambda: list(
            self.ctx.data.actions(self.symbol, market=self.market, known_on=self.day)))  # fmt: skip
        total = 0.0
        paid = [a.ex_day for a in actions if a.kind == "dividend" and a.ex_day <= until]
        start = until - timedelta(365)
        if paid:
            start = max(start, max(paid) - timedelta(SAME_AGAIN))
        for a in actions:
            if a.kind == "dividend" and start < a.ex_day <= until:
                later = (x.value for x in actions
                         if x.kind in ("split", "bonus") and x.ex_day > a.ex_day)  # fmt: skip
                total += a.value / math.prod(later)
        return total

    def index_closes(self) -> pd.Series:
        name = BENCHMARK[self.market]
        start = self.day - timedelta(400)
        ask = self.ctx.data.bars
        bars = self._once(self.shared, name, lambda: corrected(
            ask(name, start, self.day, market=self.market, known_on=self.day)))  # fmt: skip
        return bars.frame()["close"]


def over(top: float, bottom: float, what: str) -> float:
    if bottom <= 0:
        raise Unknown(f"{what} is not above zero")
    return top / bottom


def percent(top: float, bottom: float, what: str) -> float:
    return 100 * over(top, bottom, what)
