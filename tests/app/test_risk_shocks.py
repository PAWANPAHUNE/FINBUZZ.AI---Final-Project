"""Events ahead and the replay of past falls."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from .fake_data import FakeData
from .service_help import run_capability


@pytest.fixture
def do(db, founder):
    def run(name: str, data=None, **given) -> dict:
        made = run_capability(db, founder, f"risk.{name}", given, data=data or FakeData())
        return made["result"] | {"reason": made["reason"]}

    return run


def answer(result: dict) -> dict:
    assert result["payload"], result["reason"]
    return result["payload"]["data"]


def row(symbol, quantity, price=None, **more) -> dict:
    return {"symbol": symbol, "quantity": quantity, "price": price, **more}


def test_events_of_my_shares_and_of_the_market(do) -> None:
    today = date.today()
    fake = FakeData()
    fake.event("results", today + timedelta(3), "Quarterly results", "INFY")
    fake.event("results", today + timedelta(30), "Later", "HDFCBANK")
    fake.event("policy", today + timedelta(2), "Rate decision")
    data = answer(do("events", fake, symbols=["INFY", "HDFCBANK"], days=10))
    assert data["with_event"] == ["INFY"] and data["without"] == ["HDFCBANK"]
    assert [e["for"] for e in data["events"]] == ["INFY", "whole market"]


def test_no_event_found_is_not_called_safe_and_no_calendar_is_a_gap(do) -> None:
    fake = FakeData()
    fake.event("results", date.today(), "Other", "TCS")
    made = do("events", fake, symbols=["INFY"])
    assert "This calendar has no event" in made["payload"]["headline"]
    assert do("events", symbols=["INFY"])["status"] == "missing"


def crash() -> FakeData:
    """OLD halves, the index falls by 30%, NEW is listed after the fall."""
    fake = FakeData()
    days = [date(2020, 1, 13) + timedelta(n) for n in range(71)]
    count = sum(d.weekday() < 5 for d in days)
    for symbol, end, kind in (("OLD", 50, "share"), ("NIFTY50", 70, "index"),
                              ("NIFTYBANK", 60, "index")):  # fmt: skip
        path = [100 - (100 - end) * n / (count - 1) for n in range(count)]
        # Flat until the high of the index on the second day.
        fake.share(symbol, start=days[0], closes=[100, 100, *path[2:]], kind=kind)
    fake.share("NEW", start=date(2021, 1, 4), days=50, sector="Banks")
    return fake


def test_a_past_fall_on_todays_value(do) -> None:
    data = answer(do("crisis_replay", crash(), crisis="2020", holdings=[row("OLD", 10, 200)]))
    [replay] = data["replays"]
    assert replay["loss"] == pytest.approx(-1000) and replay["covered"] == 1
    assert replay["lowest"] == pytest.approx(-0.5)


def test_a_share_listed_later_is_named_and_its_index_is_shown_apart(do) -> None:
    rows = [row("OLD", 10, 200), row("NEW", 10, 200)]
    made = do("crisis_replay", crash(), crisis="2020", holdings=rows)
    [replay] = answer(made)["replays"]
    assert made["status"] == "partial" and made["reason_code"] == "not_listed_then"
    assert replay["covered"] == 0.5 and replay["loss"] == pytest.approx(-1000)
    assert replay["with_stand_in"] == pytest.approx(-1600)
    assert replay["changes"]["NEW"][1] == "index NIFTY50"

    banks = [{"sector": "banks", "index": "NIFTYBANK"}]
    made = do("crisis_replay", crash(), crisis="2020", holdings=rows, sector_indexes=banks)
    assert answer(made)["replays"][0]["with_stand_in"] == pytest.approx(-1800)


def test_a_split_after_the_fall_changes_nothing(do) -> None:
    fake = crash()
    fake.split("OLD", date(2020, 2, 3), 2)
    data = answer(do("crisis_replay", fake, crisis="2020", holdings=[row("OLD", 10, 200)]))
    assert data["replays"][0]["loss"] == pytest.approx(-1000)


def test_falls_without_prices_are_named_and_own_days_work(do) -> None:
    made = do("crisis_replay", crash(), holdings=[row("OLD", 10, 200)])
    assert len(answer(made)["replays"]) == 1 and "Financial crisis 2008" in answer(made)["gaps"]
    own = {"crisis": "own", "start": "2020-01-14", "end": "2020-03-23"}
    data = answer(do("crisis_replay", crash(), holdings=[row("OLD", 10, 200)], **own))
    assert data["replays"][0]["loss"] == pytest.approx(-1000)


def test_the_lowest_point_keeps_the_first_day_when_a_share_starts_later() -> None:
    import pandas as pd

    from finbuzz.services.risk.shocks import _lowest

    days = pd.bdate_range("2020-02-03", periods=4)
    lines = {"A": pd.Series([1, 0.5, 0.6, 0.7], days), "B": pd.Series([1.0, 1.0], days[2:])}
    # 200 at the start and 150 on the second day.
    assert _lowest(lines, {"A": 100, "B": 100}) == pytest.approx(-0.25)
