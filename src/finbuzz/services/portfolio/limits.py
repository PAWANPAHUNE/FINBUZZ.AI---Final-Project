"""Tests a book against limits. A limit is kept only when nothing unknown counts toward it."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Literal

from finbuzz.services.kit import Table
from finbuzz.services.portfolio import groups
from finbuzz.services.portfolio.book import ZERO, Book, Position
from finbuzz.services.portfolio.content import Limit
from finbuzz.services.words import show

Status = Literal["ok", "broken", "not verified"]
USUAL = (
    Limit(what="one_holding", most=Decimal(15)), Limit(what="one_sector", most=Decimal(35)),
    Limit(what="number_of_holdings", least=Decimal(15), most=Decimal(30)),
)  # fmt: skip
"""Marks many private investors use. Shown only while the person has none, and as what they are."""
USUAL_NOTE = ("You have set no limits. The usual marks come from general practice; they were not "
              "made for India, and nobody checked that they fit you.")  # fmt: skip
ONLY_ACCOUNT = (
    "No limits are saved with this portfolio, so usual marks are shown. They come from general "
    "practice; they were not made for India, and nobody checked that they fit you."
)
EACH_NOTE = ("Each portfolio is tested against its own limits. No limit is saved for all of them "
             "together.")  # fmt: skip
NOT_ALL_NOTE = ("The limits and wished shares of each portfolio belong to it. They are not used "
                "for all portfolios together.")  # fmt: skip


@dataclass(frozen=True)
class Checked:
    limit: Limit
    status: Status
    known: Decimal | None
    """What surely counts, in percent or as a count."""
    worst: Decimal | None
    """If everything unknown counted as well."""
    why: str = ""
    of: str = ""
    """Name of the portfolio, when several are tested at once."""

    @property
    def label(self) -> str:
        return f"{self.of}: {label(self.limit)}" if self.of else label(self.limit)


def usual_note(other: Iterable[str]) -> str:
    """`other`: what is said of a limit that is saved elsewhere. Then nobody "has set no limits"."""
    return ONLY_ACCOUNT if other else USUAL_NOTE


def label(limit: Limit) -> str:
    unit = "" if limit.what == "number_of_holdings" else "%"
    what = {
        "one_holding": "every single holding", "one_sector": "every single sector",
        "all_holdings": "everything but cash", "number_of_holdings": "number of holdings",
    }.get(limit.what) or (groups.find(limit.name).name if limit.what == "group"
                          else limit.name.upper())  # fmt: skip
    parts = [f"{word} {value.normalize():f}{unit}"
             for word, value in (("at least", limit.least), ("at most", limit.most))
             if value is not None]  # fmt: skip
    return f"{what}: {' and '.join(parts)}"


def check(book: Book, limits: Iterable[Limit]) -> list[Checked]:
    return [_check(book, limit) for limit in limits]


def own(book: Book) -> list[Checked]:
    """Every saved limit against the portfolio it belongs to."""
    if not book.each:
        return check(book, book.limits)
    return [replace(c, of=one.title) for one in book.each for c in check(one, one.limits)]


def _check(book: Book, limit: Limit) -> Checked:
    if limit.what == "number_of_holdings":
        lost = len(book.lost)
        known = Decimal(len(book.positions) - lost)
        why = "lost rows may be shares you already hold" if lost else ""
        found = _judge(limit, known, known + lost, why)
        return found if found.status == "broken" and limit.least is None else _holes(book, found)
    if book.unvalued:
        gone = ", ".join(sorted(p.name for p in book.unvalued)[:3])
        return Checked(limit, "not verified", None, None, f"no value of {gone}")
    if not book.total:
        return Checked(limit, "not verified", None, None, "there is nothing in it")
    parts = counted(book, limit)
    known = max(_sum(p.sure) for p in parts)
    most = max(parts, key=lambda p: _sum(p.sure) + _sum(p.maybe))
    worst = _sum(most.sure) + _sum(most.maybe)
    found = _judge(limit, book.percent(known), book.percent(worst), most.why)
    if limit.what == "symbol" and limit.name.upper() in book.strangers:
        why = f"nothing called {limit.name.upper()} is in our data"
        return replace(found, status="not verified", worst=None, why=why)
    return _holes(book, found)


def _holes(book: Book, found: Checked) -> Checked:
    """With rows missing altogether nobody knows the whole, so no percent of it holds."""
    if not book.holes:
        return found
    return replace(found, status="not verified", worst=None,
                   why="rows of your statement may be missing here")  # fmt: skip


def _judge(limit: Limit, known: Decimal, worst: Decimal, why: str) -> Checked:
    """Anything unknown that counts keeps a "most" open, also when the worst case would fit."""
    open_ = worst != known
    if (limit.most is not None and known > limit.most) or (
        limit.least is not None and worst < limit.least
    ):
        return Checked(limit, "broken", known, worst, why if open_ else "")
    sure = (limit.most is None or not open_) and (limit.least is None or known >= limit.least)
    if sure:
        return Checked(limit, "ok", known, worst, why if open_ else "")
    if limit.most is not None and worst <= limit.most:
        why += "; even if all of it counted, the limit would be kept"
    return Checked(limit, "not verified", known, worst, why)


@dataclass(frozen=True)
class Part:
    """One thing that a limit is about: what counts for sure, what may count, and why."""

    sure: list[Position]
    maybe: list[Position]
    why: str = ""


HOLDS_SHARES = tuple(k for k in groups.CLOSED if k != "bond")
"""Kinds that may have any share inside."""


def counted(book: Book, limit: Limit) -> list[Part]:
    """Each part must keep the limit. The solver and the test use the same parts."""
    lost = book.lost
    if limit.what == "all_holdings":
        return [Part(list(book.positions), [])]
    if limit.what == "one_holding":
        # Every lost row may be one more lot of any holding.
        return [Part([p], [x for x in lost if x is not p],
                     "rows that were not matched" if lost else "")
                for p in book.positions] or [Part([], [])]  # fmt: skip
    if limit.what == "one_sector":
        return _sectors(book)
    if limit.what == "symbol":
        held = book.by_symbol().get(limit.name.upper())
        inside = [] if held and held.kind in groups.CLOSED else \
            [p for p in book.positions if p.kind in HOLDS_SHARES and not p.why]  # fmt: skip
        maybe = [*lost, *inside]
        return [Part([held] if held else [], maybe, _unknown(maybe))]
    group = groups.find(limit.name)
    state = [(p, groups.belongs(group, p)[0]) for p in book.positions]
    maybe = [p for p, is_in in state if is_in == "maybe"]
    why = _unknown(maybe)
    if maybe and not group.mapped:
        why += f", because nothing in our data says what counts as {group.name}"
    return [Part([p for p, is_in in state if is_in == "yes"], maybe, why)]


def _unknown(maybe: list[Position]) -> str:
    return f"not known for {_names(maybe)}" if maybe else ""


def _sectors(book: Book) -> list[Part]:
    by_name = by_sector(book)
    open_ = by_name.pop(UNKNOWN, []) + by_name.pop(FUNDS, [])
    by_name.pop(NONE, None)
    # Your own word for a sector may be another name of one that the data has.
    typed = [p for held in by_name.values() for p in held if not p.sector]
    mixed = any(p.sector for held in by_name.values() for p in held)
    made = []
    for held in by_name.values():
        maybe = [*open_, *(p for p in typed if mixed and p not in held)]
        made.append(Part(held, maybe, f"no sector known for {_names(maybe)}" if maybe else ""))
    return made or [Part([], open_, f"no sector known for {_names(open_)}" if open_ else "")]


UNKNOWN, FUNDS, NONE = "not known", "funds, contents not known", "no company"


def by_sector(book: Book) -> dict[str, list[Position]]:
    found: dict[str, list[Position]] = {}
    for held in book.positions:
        if held.kind in groups.NO_COMPANY:
            name = NONE
        elif held.kind in groups.CLOSED and not held.why:
            name = FUNDS
        else:
            name = "" if held.why else held.sector or (held.said if held.proven else "")
        found.setdefault(name or UNKNOWN, []).append(held)
    return found


def _names(held: list[Position]) -> str:
    names = [p.symbol or p.name for p in held]
    return ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")


def _sum(held: Iterable[Position]) -> Decimal:
    return sum((p.value for p in held if p.value is not None), ZERO)


# Showing


def tables(found: Iterable[Checked], title: str = "Your limits") -> list[Table]:
    """Percent and a number of holdings are never in one column: 3 holdings are not 3%."""
    rows: dict[bool, list[list]] = {False: [], True: []}
    for c in found:
        rows[counts_holdings(c.limit)].append([c.label, c.status, two(c.known), two(c.worst),
                                               c.why])  # fmt: skip
    made = [
        Table(title=title, units=["", "", "%", "%", ""], rows=rows[False],
              columns=["Limit", "State", "Known part", "Largest possible part", "Why"]),
        Table(title="Limits on the number of holdings", rows=rows[True],
              units=["", "", "holdings", "holdings", ""],
              columns=["Limit", "State", "Known number", "Largest possible number", "Why"]),
    ]  # fmt: skip
    return [t for t in made if t.rows]


def counts_holdings(limit: Limit) -> bool:
    return limit.what == "number_of_holdings"


def two(value: Decimal | None) -> Decimal | None:
    return None if value is None else round(value, 2)


def meanings(book: Book, limits: Iterable[Limit]) -> list[Table]:
    """For each group: what made each holding count or not, from which source and day."""
    made = []
    for name in dict.fromkeys(groups.find(x.name).name for x in limits if x.what == "group"):
        group = groups.find(name)
        said = [f"industry or sector has a word that starts with {', '.join(group.words)}"]
        said += [f"or it is a member of {group.index}"] if group.index else []
        said += [f"or it is a {', '.join(group.kinds).replace('_', ' ')}"] if group.kinds else []
        said += [] if group.mapped else ["for anything else nobody can say"]
        rows = [["The rule", "", "; ".join(said), "Finbuzz"]]
        for held in book.positions:
            state, why = groups.belongs(group, held)
            rows.append([held.symbol or held.name, state, why, held.basis or "your portfolio"])
        made.append(Table(title=f"What counts as {name}", rows=rows,
                          columns=["Holding", "Counts", "Because", "Source and day"]))  # fmt: skip
    return made


def headline(found: list[Checked]) -> str:
    kept, broken, open_ = counts(found)
    parts = [f"{kept} kept", f"{broken} broken", f"{open_} not verified"]
    return f"{len(found)} limits: {', '.join(parts)}"


def counts(found: list[Checked]) -> tuple[int, int, int]:
    states = [c.status for c in found]
    return states.count("ok"), states.count("broken"), states.count("not verified")


def money(value: Decimal | None, unit: str) -> str:
    return show(None if value is None else float(round(value, 2)), unit)
