"""The first line of the health check says what could not be checked."""

# ruff: noqa: F811
from __future__ import annotations

import pytest

from .fake_data import FakeData
from .service_help import run_capability

FINE = {"income": 200000, "spending": 60000, "at_hand": 1200000, "loan_payments": 0,
        "loans_left": 0, "relying": 3, "years_needed": 10, "life_cover": 10000000,
        "health_cover": 1000000}  # fmt: skip


def ask(db, founder, **given):
    run = run_capability(db, founder, "goals.health", FINE | given, data=FakeData())["result"]
    return run["payload"]["headline"], run["status"], run["payload"]


def test_when_all_is_known_nothing_stands_out(db, founder):
    head, status, _ = ask(db, founder)
    assert "No point stands out" in head and status == "ok"


@pytest.mark.parametrize("weak", [{}, {"at_hand": 100000}])
def test_an_unknown_need_of_life_cover_stands_first(db, founder, weak):
    head, status, _ = ask(db, founder, years_needed=None, **weak)
    assert "No point stands out" not in head and status == "partial"
    assert "life insurance" in head and "not checked" in head
    assert ("1 of 5 points" in head) == bool(weak)


def test_a_loan_without_its_interest_is_not_called_fine(db, founder):
    """A card at 40% would come before any investment, so its rate has to be asked for."""
    loan = {"loan_payments": 5000, "loans_left": 200000, "at_hand": 1200000}
    head, status, _ = ask(db, founder, **loan)
    assert status == "partial" and "interest" in head
    head, status, _ = ask(db, founder, **loan, dearest_rate=9)
    assert status == "ok" and "No point stands out" in head
