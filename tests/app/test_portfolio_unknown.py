"""What Finbuzz cannot check is never called kept: every limit with every kind of unknown."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal as D
from itertools import product
from typing import get_args

import pytest
from pydantic import ValidationError

from finbuzz.services.portfolio import groups, plans
from finbuzz.services.portfolio.book import Book, Position
from finbuzz.services.portfolio.content import Limit, Target
from finbuzz.services.portfolio.limits import check


def _held(key: str, value: float | None, sector="", industry="", kind="share", **more) -> Position:
    return Position(
        key=key, symbol=key, name=key, kind=kind, quantity=D(1), sector=sector, industry=industry,
        price=None if value is None else D(str(value)), **more,
    )  # fmt: skip


BANK = _held("HDFCBANK", 40, "Financial Services", "Private Sector Bank")
SOFT = _held("INFY", 60, "Information Technology", "Software")
KNOWN = Book(market="IN", positions=(BANK, SOFT), cash=D(300))


def _with(*more: Position, **changed) -> Book:
    return replace(KNOWN, positions=(*KNOWN.positions, *more), **changed)


UNKNOWN = {
    "a row that was not matched": _with(_held("row 3", 10, why="nobody knows it")),
    "a holding without a price": _with(_held("NOPRICE", None, "Healthcare", "Hospital")),
    "rows of the statement that were not used": _with(holes="rows_not_used"),
}
INSIDE = {
    "a fund": _with(_held("FUND", 10, kind="fund")),
    "an ETF": _with(_held("MIXETF", 10, kind="etf")),
    "a trust": _with(_held("TRUST", 10, kind="trust")),
    "something nobody named": _with(_held("THING", 10, kind="not known", proven=False)),
}
NO_SECTOR = {"a share without a sector": _with(_held("NEW", 10))}
WIDE = {
    "group": {"name": "banks", "most": 90}, "symbol": {"name": "INFY", "most": 90},
    "one_holding": {"most": 90}, "one_sector": {"most": 90}, "all_holdings": {"most": 90},
    "number_of_holdings": {"most": 90},
}  # fmt: skip
"""Limits that all known holdings keep with ease."""
OPEN = ("group", "symbol", "one_sector")


def _state(book: Book, what: str) -> str:
    (found,) = check(book, [Limit(what=what, **WIDE[what])])
    if found.status == "not verified":
        assert found.why, "it must say why"
    return found.status


def test_every_kind_of_limit_is_in_this_test() -> None:
    assert set(WIDE) == set(get_args(Limit.model_fields["what"].annotation))
    assert {_state(KNOWN, what) for what in WIDE} == {"ok"}


@pytest.mark.parametrize(("unknown", "what"), [*product(UNKNOWN, WIDE)])
def test_no_limit_is_kept_beside_something_unknown(unknown, what) -> None:
    if (unknown, what) in {
        # All of it is invested money with a value, whatever it is.
        ("a row that was not matched", "all_holdings"),
        # A holding is one holding with or without a price.
        ("a holding without a price", "number_of_holdings"),
    }:
        assert _state(UNKNOWN[unknown], what) == "ok"
        return
    assert _state(UNKNOWN[unknown], what) == "not verified"


@pytest.mark.parametrize(("unknown", "what"), [*product(INSIDE, OPEN)])
def test_what_a_fund_holds_may_be_the_share_the_group_or_the_sector(unknown, what) -> None:
    assert _state(INSIDE[unknown], what) == "not verified"


@pytest.mark.parametrize("what", ["group", "one_sector"])
def test_a_share_without_a_sector_may_be_in_any(what) -> None:
    assert _state(NO_SECTOR["a share without a sector"], what) == "not verified"


def test_a_limit_on_a_share_that_nobody_knows_is_not_verified() -> None:
    book = replace(KNOWN, strangers=frozenset({"INFYY"}))
    (found,) = check(book, [Limit(what="symbol", name="INFYY", most=D(10))])
    assert found.status == "not verified" and "INFYY" in found.why


def test_a_cap_on_a_fund_itself_is_no_question_of_what_is_in_other_funds() -> None:
    book = _with(_held("FUND", 10, kind="fund"), _held("MIXETF", 10, kind="etf"))
    (found,) = check(book, [Limit(what="symbol", name="MIXETF", most=D(10))])
    assert found.status == "ok"


HUL = _held("HINDUNILVR", 50, "Fast Moving Consumer Goods", "Personal Care")
SBI = _held("SBIN", 50, "Financial Services", "Public Sector Bank")


@pytest.mark.parametrize(
    ("name", "held", "wanted"),
    [
        ("FMCG", HUL, "yes"), ("consumer goods", HUL, "yes"), ("FMCG", SOFT, "no"),
        ("FMCG", _held("X", 1, "Consumer Defensive", "Packaged Foods"), "yes"),
        ("private banks", BANK, "yes"), ("private sector banks", BANK, "yes"),
        ("private banks", SBI, "no"), ("private banks", SOFT, "no"),
        ("private banks", _held("X", 1, "Financial Services", "Banks - Regional"), "maybe"),
        ("private banks", _held("X", 1, said="Banks"), "maybe"),
        ("PSU banks", SBI, "yes"), ("public sector banks", BANK, "no"),
        ("PSU banks", _held("X", 1, "Financial Services", "Banks", indexes=("NIFTYPSUBANK",)),
         "yes"),
        ("PSU", SBI, "yes"), ("PSU", BANK, "no"), ("PSU", HUL, "maybe"), ("PSU", SOFT, "maybe"),
        ("gold", _held("SGB", 1, kind="gold_bond"), "yes"), ("gold", SOFT, "no"),
        ("gold", _held("GOLDBEES", 1, kind="etf"), "maybe"),
        ("bonds", _held("GSEC", 1, kind="government_bond"), "yes"),
        ("bonds", _held("NCD", 1, kind="bond"), "yes"), ("bonds", SOFT, "no"),
        ("green things", SOFT, "maybe"), ("green things", _held("G", 1, kind="gold_bond"), "maybe"),
        ("green things", _held("X", 1, "Energy", "Green Things and More"), "yes"),
        ("textiles", _held("X", 1, "Textiles", "Garments"), "yes"), ("textiles", SOFT, "no"),
        ("cement", _held("X", 1, "Construction Materials", "Cement & Cement Products"), "yes"),
        ("cement", _held("X", 1, "Construction Materials"), "maybe"),
        ("banks", _held("X", 1, said="Something of mine"), "maybe"),
        ("pharma", _held("X", 1, said="Healthcare"), "maybe"),
    ],
)  # fmt: skip
def test_only_what_the_data_can_say_is_a_yes_or_a_no(name, held, wanted) -> None:
    assert groups.belongs(groups.find(name), held)[0] == wanted


def test_units_of_a_trust_are_traded_like_shares_and_counted_as_trusts() -> None:
    held = [
        replace(_held(key, 10, "Realty", "REIT", kind=kind), live=True)
        for key, kind in (("EMBASSY", "reit"), ("PGINVIT", "invit"), ("SGB", "gold_bond"))
    ]
    assert [p.tradable for p in held] == [True, True, False]
    found = plans.members(_with(*held), Target(what="kind", name="trust", percent=D(5)))
    assert found == {"EMBASSY", "PGINVIT"}
    assert groups.belongs(groups.find("property"), held[0])[0] == "yes"


def test_a_group_that_nobody_can_map_is_never_kept() -> None:
    (found,) = check(KNOWN, [Limit(what="group", name="green things", most=D(10))])
    assert found.status == "not verified" and "green things" in found.why


def test_two_words_for_one_sector_are_not_two_sectors() -> None:
    mine = _held("OTHER", 60, said="Computers")
    (found,) = check(_with(mine), [Limit(what="one_sector", most=D(20))])
    assert found.status == "not verified" and float(found.worst) > 20


def test_a_least_for_every_sector_makes_no_sense() -> None:
    with pytest.raises(ValidationError):
        Limit(what="one_sector", least=D(5))


@pytest.mark.parametrize(
    ("limit", "members"),
    [
        ({"what": "one_sector"}, {"FUND"}),
        ({"what": "symbol", "name": "INFY"}, {"FUND"}),
        ({"what": "symbol", "name": "ITC"}, {"FUND"}),
        ({"what": "group", "name": "banks"}, {"FUND"}),
    ],
)
def test_the_solver_counts_the_unknown_also_when_nothing_else_is_known(limit, members) -> None:
    book = Book(market="IN", positions=(_held("FUND", 10, kind="etf"),), cash=D(90))
    rules = plans._rules(book, Limit(**limit, most=D(5)), True)
    assert [set(r.members) for r in rules] == [members]
