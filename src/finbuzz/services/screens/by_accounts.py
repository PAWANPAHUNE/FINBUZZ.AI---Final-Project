"""Measures from the accounts, as they were public on the day."""

from __future__ import annotations

from collections.abc import Callable

from finbuzz.services.screens.measured import CRORE, Share, Unknown, over, percent

Of = Callable[[Share], float]
WORDS = {"net_profit": "profit", "total_debt": "debt", "free_cash_flow": "free cash flow"}


def _word(name: str) -> str:
    return WORDS.get(name, name.replace("_", " "))


def ratio(top: str, bottom: str, *, finance: str = "", as_percent: bool = False) -> Of:
    """`finance`: what the figure is about, when it means something else for a bank."""

    def of(s: Share) -> float:
        if finance:
            s.no_finance(finance)
        made = over(s.figure(top), s.figure(bottom), _word(bottom))
        return 100 * made if as_percent else made

    return of


def price_on(name: str, finance: str = "") -> Of:
    def of(s: Share) -> float:
        if finance:
            s.no_finance(finance)
        return over(s.market_value(), s.figure(name), _word(name))

    return of


def whole_on(name: str) -> Of:
    return lambda s: over(s.whole_value(), s.figure(name), _word(name))


def growth(name: str, years: int = 1) -> Of:
    """For each year. A start of zero or a loss has no growth in percent."""

    def of(s: Share) -> float:
        old = (
            f"{_word(name)} of {years} years before" if years > 1 else f"last year's {_word(name)}"
        )
        times = over(s.figure(name), s.figure(name, years), old)
        if years > 1 and times < 0:
            raise Unknown(f"{_word(name)} turned into a loss")
        return 100 * (times ** (1 / years) - 1)

    return of


def each_share_growth(s: Share) -> float:
    now = s.figure("net_profit") / over(s.figure("shares"), 1, "the number of shares")
    old = s.figure("net_profit", 1) / over(s.figure("shares", 1), 1, "the number of shares")
    return 100 * (over(now, old, "last year's profit for a share") - 1)


def quarter_growth(name: str, word: str) -> Of:
    return lambda s: 100 * (over(s.quarter(name), s.quarter(name, 4),
                                 f"{word} of the same quarter a year before") - 1)  # fmt: skip


def peg(s: Share) -> float:
    grown = growth("net_profit")(s)
    return over(price_on("net_profit")(s), grown, "growth of profit")


def on_capital(s: Share) -> float:
    s.no_finance("capital")
    used = s.figure("total_assets") - s.figure("current_liabilities")
    return percent(s.figure("ebit"), used, "capital in use")


def quick(s: Share) -> float:
    s.no_finance("this ratio")
    ready = s.figure("current_assets") - s.figure("inventory")
    return over(ready, s.figure("current_liabilities"), "current liabilities")


def payout(s: Share) -> float:
    return percent(abs(s.figure("dividends_paid")), s.figure("net_profit"), "profit")


def dividend_yield(s: Share) -> float:
    return 100 * s.dividends() / s.price


def dividend_growth(years: int) -> Of:
    def of(s: Share) -> float:
        when = f"{years} years before" if years > 1 else "the year before"
        times = over(s.dividends(), s.dividends(years), f"the dividend of {when}")
        return 100 * (times ** (1 / years) - 1)

    return of


def market_value(s: Share) -> float:
    return s.market_value() / CRORE


def shares(s: Share) -> float:
    return s.figure("shares") / CRORE


def years_listed(s: Share) -> float:
    if s.about.listed_on is None:
        raise Unknown("its first day on the exchange is not known. A saved list of the exchange "
                      "has it")  # fmt: skip
    return (s.day - s.about.listed_on).days / 365.25
