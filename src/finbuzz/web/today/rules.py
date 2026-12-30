"""What deserves a look today. Every rule compares something of your own with a limit, a day or a
stop that you saved. None of them says what to do about it.

A rule gives what it found and what it could not check. "Nothing to look at" may be said only when
both are empty.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from typing import NamedTuple

from finbuzz.data import reading, rulebook
from finbuzz.data.contracts import DataGap
from finbuzz.finance.lots import ONE, ZERO, Sold
from finbuzz.services.portfolio import limits
from finbuzz.services.portfolio.book import ALL, Book, Position
from finbuzz.services.risk import own
from finbuzz.services.risk.limits import _whose
from finbuzz.services.tax.sale_sums import first_long_day
from finbuzz.services.words import grouped, many, show
from finbuzz.web.today.lots import NAMED, Piece, listed, pieces
from finbuzz.web.today.saved import FUNDS, LOOK_AHEAD, Held

MOST = 3
NEAR_STOP = 3.0
"""Percent of the price. Our own choice."""
TAX_AHEAD = timedelta(30)
"""A day further away is no news of today. Our own choice."""
SURELY_OLD = timedelta(4)
"""No holiday of the exchange closes it for longer, so older prices are old for certain."""
KEPT_BACK = "The closing prices here may be shown only to the owner of this Finbuzz"
YOURS = "Your own entries"


@dataclass(frozen=True)
class Look:
    rule: str
    title: str
    why: str
    figure: dict
    limit: str | None
    """The limit of yours that it was compared with, in words."""
    source: str
    day: date
    feature: str
    opens: str
    button: str
    brings: dict = field(default_factory=dict)
    weight: float = 0
    """The size among looks of the same rule. Only for the order."""

    def shown(self) -> dict:
        return {k: v for k, v in asdict(self).items() if k != "weight"}


class Checked(NamedTuple):
    looks: list[Look]
    open: list[str]
    """What could not be checked, and why."""


Rule = Callable[[Held], Checked]


def say_day(day: date) -> str:
    return f"{day:%a} {day.day} {day:%b %Y}"


def percent(value: float | Decimal, places: int = 1) -> str:
    return f"{grouped(float(value), places)}%"


def rupees(value: float | Decimal) -> str:
    return show(round(float(value), 2), "INR")


def _figure(label: str, value: float | Decimal | int, unit: str) -> dict:
    return {"label": label, "value": round(float(value), 2), "unit": unit}


# Prices


def old_data(held: Held) -> Checked:
    if held.kept_back:
        return Checked([], [KEPT_BACK])
    if held.last is None:
        return Checked([], ["No closing price is saved here yet. Prices come with the first "
                            "answer about a share"])  # fmt: skip
    late = held.open_day - held.last
    behind = [f"{s} ({say_day(c.day)})" for s in sorted(held.symbols)
              if (c := held.closes.get(s)) and c.day < held.last
              and c.source not in FUNDS]  # fmt: skip
    said = [f"The newest closing price of some is older than the others: {listed(behind)}. What is "
            "said about them is of that day"] if behind else []  # fmt: skip
    if not late:
        return Checked([], said)
    if not held.knows_holidays and late <= SURELY_OLD:
        return Checked([], [
            f"The newest prices are of {say_day(held.last)}. Whether the exchange was open since "
            "then is not known, because its list of holidays is not saved here", *said,
        ])  # fmt: skip
    return Checked([Look(
        rule="old_data", title=f"The newest prices are of {say_day(held.last)}",
        why=f"The exchange was open until {say_day(held.open_day)}. All that rests on prices here "
            "is of the older day.",
        figure=_figure("Days behind", late.days, "days"), limit=None, source=_sources(held),
        day=held.last, feature="market", opens="data.sources", button="See the sources",
    )], said)  # fmt: skip


def _sources(held: Held) -> str:
    return ", ".join(sorted({c.source for c in held.closes.values() if c.day == held.last}))


# Your limits


def over_limit(held: Held) -> Checked:
    if held.kept_back:
        return Checked([], [KEPT_BACK])
    if held.whole is None and not held.locked:
        return Checked([], ["No portfolio is saved, so nothing can be compared with your limits"])
    looks, open_ = [], [f"{name} could not be opened" for name in held.locked]
    for one in held.books:
        for found in limits.check(one, one.limits):
            if found.status == "broken":
                looks.append(_portfolio_limit(held, one, found))
            elif found.status == "not verified":
                open_.append(f"{one.title}, {found.label}: {found.why}")
    if held.limits and held.whole:
        saved = own.Saved(held.limits.most_position, held.limits.account, "IN")
        compared = own.compare(saved, held.whole)
        looks += [_account_limit(held, saved, name) for name in compared.above]
        if compared.state == "not verified":
            open_.append(f"Your limit for one share: not everything in {_whole(held)} has a known "
                         "value")  # fmt: skip
    if not held.limits and not any(b.limits for b in held.books):
        open_.append("You have saved no limits, so there is nothing to compare your shares with")
    return Checked(looks, open_)


def _whole(held: Held) -> str:
    names = held.whole.names if held.whole else ()
    return names[0] if len(names) == 1 else ALL


def _portfolio_limit(held: Held, book: Book, found: limits.Checked) -> Look:
    counts = found.limit.what == "number_of_holdings"
    known = found.known or Decimal(0)
    now = many(int(known), "holding") if counts else percent(known)
    return Look(
        rule="over_limit", title=_title(book, found),
        why=f"{'It has' if counts else 'It is'} {now}{'' if counts else f' of {book.title}'} at "
            f"the closing prices of {say_day(_priced(held, book))}. You set: {found.label}.",
        figure=_figure("Holdings" if counts else f"Part of {book.title}", known,
                       "" if counts else "%"),
        limit=found.label, source=_from(held, book), day=_priced(held, book),
        feature="portfolio", opens="portfolio.health", brings={"portfolio": book.names[0]},
        button="See your limits", weight=float(_beyond(found)),
    )  # fmt: skip


def _title(book: Book, found: limits.Checked) -> str:
    limit, known = found.limit, found.known or Decimal(0)
    side = "above" if limit.most is not None and known > limit.most else "below"
    if limit.what == "one_holding":
        return f"{_largest(book).name} is above your limit for one holding"
    if limit.what == "one_sector":
        by = {n: sum((p.value or 0 for p in held), Decimal(0))
              for n, held in limits.by_sector(book).items()
              if n not in (limits.UNKNOWN, limits.FUNDS, limits.NONE)}  # fmt: skip
        return f"{max(by, key=lambda n: by[n])} is above your limit for one sector"
    if limit.what == "number_of_holdings":
        return f"{book.title} has {'more' if side == 'above' else 'fewer'} holdings than you set"
    if limit.what == "all_holdings":
        return f"What {book.title} has invested is {side} your limit"
    name = limit.name.upper() if limit.what == "symbol" else limit.name.capitalize()
    return f"{name} is {side} your limit in {book.title}"


def _largest(book: Book) -> Position:
    return max(book.positions, key=lambda p: p.value or Decimal(0))


def _beyond(found: limits.Checked) -> Decimal:
    known, limit = found.known or Decimal(0), found.limit
    if limit.most is not None and known > limit.most:
        return known - limit.most
    return (limit.least or Decimal(0)) - known


def _account_limit(held: Held, saved: own.Saved, name: str) -> Look:
    assert held.whole is not None
    worth = sum((p.value or Decimal(0) for p in held.whole.positions
                 if name in (p.symbol, p.name)), Decimal(0))  # fmt: skip
    part = 100 * worth / saved.account
    day, usual = _priced(held, held.whole), is_usual("most_position", saved.percent)
    return Look(
        rule="over_limit", title=f"{name} is above your limit for one share",
        why=f"{rupees(worth)} in {name} is {percent(part)} of the account of "
            f"{rupees(saved.account)} that you saved with your limits, at the closing prices of "
            f"{say_day(day)}. {_set(usual, f'at most {saved.percent:g}%')}",
        figure=_figure("Part of your account", part, "%"),
        limit=f"at most {saved.percent:g}%{_marked(usual)}",
        source=_from(held, held.whole), day=day, feature="portfolio", opens="risk.exposure",
        brings={}, button="See how it is spread", weight=float(part - saved.percent),
    )  # fmt: skip


def is_usual(name: str, value: object) -> bool:
    """A box that was left empty is saved with the usual value. Nobody set that."""
    return bool(_whose(name, value))


def _set(usual: bool, limit: str) -> str:
    return f"The usual limit counts here: {limit}." if usual else f"You set: {limit}."


def _marked(usual: bool) -> str:
    return " (the usual value)" if usual else ""


def _priced(held: Held, book: Book) -> date:
    """The oldest price in it."""
    return book.as_of or held.last or held.today


def _from(held: Held, book: Book) -> str:
    used = {held.closes[p.symbol].source for p in book.positions
            if p.live and p.symbol in held.closes}  # fmt: skip
    return ", ".join(sorted(used)) or YOURS


# Your stops


def near_stop(held: Held) -> Checked:
    if not held.trades:
        return Checked([], [])
    if held.kept_back:
        return Checked([], [KEPT_BACK])
    looks, open_ = [], []
    for trade in held.trades:
        name, close = trade["symbol"], held.closes.get(trade["symbol"])
        if trade["stop"] is None:
            open_.append(f"Your open position in {name} has no stop")
        elif trade["point_value"] != 1:
            open_.append(f"The price of your {trade['kind']} on {name} is not saved here")
        elif close is None:
            open_.append(f"No closing price of {name} is saved, so its stop was not compared")
        elif _split_since(held, trade, close.day):
            open_.append(f"{name} had a split or bonus after you set its stop, so the two do not "
                         "compare. Enter the split in your journal")  # fmt: skip
        else:
            if held.last and close.day < held.last:
                open_.append(f"The newest closing price of {name} is of {say_day(close.day)}, so "
                             "its stop was not compared with a newer one")  # fmt: skip
            if look := _stop(held, trade):
                looks.append(look)
    return Checked(looks, open_)


def _split_since(held: Held, trade: dict, until: date) -> bool:
    since = max(d for d in (trade["opened_on"], trade["split_on"], date.min) if d)
    return any(a["kind"] in reading.SHARES and since < a["ex_day"] <= until
               for a in held.actions.get(trade["symbol"], []))  # fmt: skip


def _stop(held: Held, trade: dict) -> Look | None:
    name, close = trade["symbol"], held.closes[trade["symbol"]]
    above = close.last - trade["stop"]
    room = float(100 * (-above if trade["short"] else above) / close.last)
    if room > NEAR_STOP:
        return None
    past = room <= 0
    side = "below" if above < 0 else "above"
    where = f"at your stop of {rupees(trade['stop'])}" if not above else \
        f"{percent(abs(room))} {side} your stop of {rupees(trade['stop'])}"  # fmt: skip
    return Look(
        rule="near_stop",
        title=f"{name} closed {'past' if past and above else 'at' if past else 'near'} your stop",
        why=f"It closed at {rupees(close.last)} on {say_day(close.day)}, {where}.",
        figure=_figure("Room to your stop", room, "%"),
        limit=f"your stop of {rupees(trade['stop'])}", source=close.source, day=close.day,
        feature="journal", opens="journal.idea", brings={"idea": str(trade["id"])},
        button="See your idea", weight=100 - room if past else -room,
    )  # fmt: skip


# Dates


AHEAD_KINDS = {"dividend": "goes without its dividend", "bonus": "goes without its bonus shares",
               "split": "is split"}  # fmt: skip


def dates_ahead(held: Held) -> Checked:
    if not held.symbols:
        return Checked([], [])
    if held.dates is None:
        return Checked([], ["The exchange's dates may be shown only to the owner of this Finbuzz"])
    open_ = []
    if held.dates.missing:
        days = held.dates.missing
        said = say_day(days[0]) + (f" to {say_day(days[-1])}" if len(days) > 1 else "")
        open_.append(f"No list of company dates is saved for {said}, so results and dividends of "
                     "your shares may be missing. It comes with NSE's daily files")  # fmt: skip
    return Checked([*_results(held), *_actions(held)], open_)


def _results(held: Held) -> list[Look]:
    assert held.dates is not None
    days = held.limits.event_days if held.limits else LOOK_AHEAD
    until = held.today + timedelta(days)
    found = _once(e for e in held.dates.found if e["kind"] == "results" and e["day"] <= until)
    if not found:
        return []
    first = found[0]
    others = f" Also {listed(_on(e) for e in found[1:])}." if found[1:] else ""
    return [Look(
        rule="results_ahead", title=f"{listed(e['symbol'] for e in found)} "
        f"{'gives' if len({e['symbol'] for e in found}) == 1 else 'give'} results soon",
        why=f"{_on(first)}. A price often moves more on such a day.{others}",
        figure=_figure("Days to the first", (first["day"] - held.today).days, "days"),
        limit=f"look twice when results are due within {many(days, 'day')}"
              f"{_marked(is_usual('event_days', days))}" if held.limits else None,
        source=first["source"], day=first["day"], feature="news", opens="news.calendar",
        brings={"symbols": list(dict.fromkeys(e["symbol"] for e in found))},
        button="See the dates",
    )]  # fmt: skip


def _actions(held: Held) -> list[Look]:
    assert held.dates is not None
    until = held.today + timedelta(LOOK_AHEAD)
    found = _once(e for e in held.dates.found if e["kind"] in AHEAD_KINDS and e["day"] <= until)
    if not found:
        return []
    first = found[0]
    said = "; ".join(f"{e['symbol']} {AHEAD_KINDS[e['kind']]} from {say_day(e['day'])}"
                     for e in found[:NAMED])  # fmt: skip
    more = f"; and {len(found) - NAMED} more" if len(found) > NAMED else ""
    return [Look(
        rule="dividend_ahead", title=f"{first['symbol']} {AHEAD_KINDS[first['kind']]} on "
        f"{say_day(first['day'])}",
        why=f"{said}{more}. The price is usually lower from that day on for this reason alone.",
        figure=_figure("Days to the first", (first["day"] - held.today).days, "days"),
        limit=None, source=first["source"], day=first["day"], feature="news",
        opens="news.calendar",
        brings={"symbols": list(dict.fromkeys(e["symbol"] for e in found))},
        button="See the dates",
    )]  # fmt: skip


def _once(found: Iterable[dict]) -> list[dict]:
    kept = {(e["symbol"], e["kind"], e["day"]): e for e in found}
    return sorted(kept.values(), key=lambda e: (e["day"], e["symbol"]))


def _on(event: dict) -> str:
    return f"{event['symbol']} on {say_day(event['day'])}"


# Tax


def tax_from(held: Held) -> Checked:
    """A gain counts as long-term, and is taxed less, from a day on that the law fixes."""
    lots, open_ = pieces(held)
    if held.kept_back and lots:
        return Checked([], [KEPT_BACK])
    looks = []
    for one in lots:
        close = held.closes.get(one.symbol)
        if close is None:
            open_.append(f"No closing price of {one.symbol} is saved, so whether there is a gain "
                         "is not known")  # fmt: skip
            continue
        if Fraction(close.last) <= one.cost:
            continue
        try:
            look = _long_from(held, one, Fraction(close.last))
        except DataGap as gap:
            open_.append(f"The tax rule for {one.symbol} is not known: {gap.reason}")
            continue
        looks += [look] if look else []
    return Checked(looks, open_)


def _law(name: str, on: date) -> object:
    return rulebook.value(name, on).value


def _long_from(held: Held, one: Piece, price: Fraction) -> Look | None:
    now = Sold(symbol=one.symbol, account="", sold_on=held.today, held_from=one.since,
               quantity=one.quantity, proceeds=price * one.quantity, expenses=ZERO,
               cost=one.cost * one.quantity, stt=ZERO, came="bought", grown=ONE)  # fmt: skip
    day = first_long_day(_law, "share", now)  # type: ignore[arg-type]
    if day is None or day > held.today + TAX_AHEAD:
        return None
    short, long = (float(_law(f"tax.equity.{t}_term", held.today)) for t in ("short", "long"))
    free = float(_law("tax.equity.long_term_free", held.today))  # type: ignore[arg-type]
    gain = float((price - one.cost) * one.quantity)
    close = held.closes[one.symbol]
    count = f"{float(one.quantity):g} {one.symbol}"
    return Look(
        rule="tax_from", title=f"{count} count as held long from {say_day(day)}",
        why=f"You hold them since {say_day(one.since)}, and at the close of {say_day(close.day)} "
            f"they are {rupees(gain)} above what you paid. From {say_day(day)} on, such a gain is "
            f"taxed at {long:g}% above {rupees(free)} a year, and until then at {short:g}%. This "
            "is a calculation and not tax advice.",
        figure=_figure("Gain on paper", gain, "INR"), limit=None, source=close.source, day=day,
        feature="tax", opens="tax.if_i_sell",
        brings={"symbol": one.symbol, "quantity": f"{float(one.quantity):g}",
                "paid": f"{float(one.cost):.2f}", "bought": one.since.isoformat()},
        button="See the tax by day", weight=gain,
    )  # fmt: skip


# All of them


RULES: dict[str, Rule] = {
    "old_data": old_data, "near_stop": near_stop, "over_limit": over_limit,
    "dates_ahead": dates_ahead, "tax_from": tax_from,
}  # fmt: skip
ORDER = ("old_data", "past_stop", "over_limit", "results_ahead", "near_stop", "tax_from",
         "dividend_ahead")  # fmt: skip
"""What rests on nothing else first: with old prices, all the others are of an old day."""


def check(held: Held) -> tuple[list[Look], list[Look], list[dict]]:
    """The first three, the others, and what could not be checked."""
    looks: list[Look] = []
    open_: list[dict] = []
    for name, rule in RULES.items():
        found = rule(held)
        looks += found.looks
        open_ += [{"rule": name, "why": f"{why}."} for why in dict.fromkeys(found.open)]
    looks.sort(key=lambda x: (ORDER.index(_place(x)), -x.weight, x.title))
    return looks[:MOST], looks[MOST:], open_


def _place(look: Look) -> str:
    past = look.rule == "near_stop" and look.figure["value"] <= 0
    return "past_stop" if past else look.rule
