"""Holdings are compared with the limits you saved, and the answer names what it compared."""

from __future__ import annotations

from datetime import date

import pytest

from finbuzz.services.risk import own
from finbuzz.services.risk.limits import RiskLimits

from .fake_data import FakeData
from .service_help import run_capability

HELD = [
    {"symbol": f"S{n:02d}", "quantity": 100, "average_cost": 80, "price": 180 if n == 0 else 100,
     "sector": f"sector {n}"} for n in range(12)
]  # fmt: skip
"""S00 is 18,000 of 1,28,000 = 14.06%, each other one 7.81%."""
ALL = 128_000


@pytest.fixture
def look(db, founder):
    data = FakeData(today=date(2026, 3, 11))
    for held in HELD:
        data.share(held["symbol"], price=100, days=10, sector=held["sector"])

    def run(name: str = "risk.exposure", **given) -> dict:
        given = {"holdings": HELD, **given} if name == "risk.exposure" else given
        made = run_capability(db, founder, name, given, data=data)
        assert made["result"]["payload"], made["reason"]
        return made["result"]["payload"]

    return run


@pytest.mark.parametrize(
    ("saved", "typed", "broken"),
    [(10, None, True), (15, None, False), (14, None, True), (10, 25, True), (25, 10, True),
     (None, 10, True), (None, None, False), (None, 15, False)],
)  # fmt: skip
def test_the_stricter_of_saved_and_typed_counts(look, saved, typed, broken):
    if saved:
        look("risk.set_limits", account=ALL, most_position=saved)
    made = look(**({"most_position": typed} if typed else {}))
    assert bool(made["data"]["passed"]) is broken
    if broken:
        first = made["data"]["passed"][0]
        assert first["limit"] == min(x for x in (saved, typed) if x)
        assert first["whose"] == "yours"
        assert first["of"] == ("everything" if first["limit"] == typed else "your account")


@pytest.mark.parametrize(("account", "now"), [(1_000_000, None), (100_000, 18.0)])
def test_a_saved_limit_is_of_the_account_it_was_saved_with(look, account, now):
    """As in the check before a trade. 18,000 are 1.8% of ₹10,00,000 and 18% of ₹1,00,000."""
    look("risk.set_limits", account=account, most_position=15)
    made = look()
    assert [p["now"] for p in made["data"]["passed"]] == ([now] if now else [])
    assert any("15% for one share counts against the account" in n for n in made["notes"])


def test_it_never_says_all_your_limits(look):
    look("risk.set_limits", account=ALL, most_position=15)
    made = look()
    assert "all your limits" not in made["headline"]
    assert (
        "holding 15% of your account" in made["headline"] and "not checked here" in made["headline"]
    )
    assert "Loss stop" in " ".join(made["notes"])


def test_a_habit_is_not_called_your_limit(look):
    made = look()
    assert made["headline"].startswith("You are inside the usual marks")
    assert "usual mark is only a common habit" in " ".join(made["notes"])
    made = look(holdings=HELD[:2])  # 18,000 and 10,000: 64% and 36%, also in their sectors.
    assert made["headline"].startswith("2 usual marks are exceeded")
    assert {p["whose"] for p in made["data"]["passed"]} == {"a usual mark, not yours"}


def test_every_limit_that_can_be_saved_is_compared_or_named():
    named = {n for group in own.ELSEWHERE.values() for n in group}
    assert {*RiskLimits.model_fields} == {"account", "market", "most_position", *named}


def test_the_limit_of_another_market_does_not_count(look):
    look("risk.set_limits", account=1_000_000, most_position=10, market="US")
    assert look()["data"]["passed"] == []
