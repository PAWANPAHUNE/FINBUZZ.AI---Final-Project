"""Release days: the ones the user typed in, and the days the pattern of the past suggests."""

from __future__ import annotations

from datetime import date, timedelta

import psycopg
import pytest
from psycopg.types.json import Jsonb

from finbuzz.core.config import Settings
from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.services.saving import local_day

from .conftest import member
from .fake_data import FakeData
from .service_help import run_capability
from .test_base_holds import source
from .test_macro_board import month_ends
from .test_market_breadth import answer

DAY = local_day("IN") + timedelta(5)
RBI = {"name": "RBI rate decision", "day": str(DAY), "country": "IN", "weight": 3,
       "forecast": "no change", "link": "https://example.org/rbi"}  # fmt: skip


def add(db: Database, user: User, **more: object) -> dict:
    return run_capability(db, user, "macro.add_release", {**RBI, **more}, data=FakeData())


def listed(db: Database, user: User, given: dict | None = None, data: FakeData | None = None):
    return run_capability(db, user, "macro.release_dates", given or {}, data=data or FakeData())


def typed(found: dict) -> list[list]:
    return next(t["rows"] for t in found["tables"] if t["title"] == "Days you saved")


def test_a_typed_day_is_listed_with_its_forecast_and_can_be_taken_away(
    db: Database, founder: User
) -> None:
    made = answer(add(db, founder))
    row = typed(answer(listed(db, founder)))[0]
    assert row[:5] == [str(DAY), "RBI rate decision", "India", "high", "no change"]
    given = {"release": made["data"]["id"]}
    answer(run_capability(db, founder, "macro.remove_release", given, data=FakeData()))
    assert typed(answer(listed(db, founder))) == []


def test_a_day_that_came_from_closed_data_keeps_that_rule(db, founder, owner) -> None:
    answer(add(db, founder))
    owner.execute("UPDATE release_dates SET made_from = %s",
                  (Jsonb([source().model_dump(mode="json")]),))  # fmt: skip
    assert "nse" in [s["provider"] for s in listed(db, founder)["result"]["sources"]]


def test_the_same_release_again_replaces_the_forecast(db: Database, founder: User) -> None:
    answer(add(db, founder))
    second = answer(add(db, founder, name="rbi RATE decision", forecast="cut"))
    rows = typed(answer(listed(db, founder)))
    assert [r[4] for r in rows] == ["cut"]
    assert "replaced" in second["headline"]


def test_small_releases_and_other_countries_can_be_left_out(db: Database, founder: User) -> None:
    answer(add(db, founder))
    answer(add(db, founder, name="Car sales", weight=1))
    answer(add(db, founder, name="US jobs report", country="US"))
    assert len(typed(answer(listed(db, founder)))) == 3
    small = answer(listed(db, founder, {"country": "IN", "least_weight": 2}))
    assert [r[1] for r in typed(small)] == ["RBI rate decision"]


def test_an_empty_list_never_says_that_nothing_is_due(db: Database, founder: User) -> None:
    run = listed(db, founder)
    assert run["result"]["status"] == "partial"
    assert "does not mean" in " ".join(answer(run)["notes"])


def test_another_user_sees_nothing_and_removes_nothing(
    db: Database, founder: User, settings: Settings, owner: psycopg.Connection
) -> None:
    friend = member(settings, owner, "friend@example.com")
    made = answer(add(db, founder))
    assert typed(answer(listed(db, friend))) == []
    given = {"release": made["data"]["id"]}
    run = run_capability(db, friend, "macro.remove_release", given, data=FakeData())
    assert run["result"]["status"] == "missing"
    assert len(typed(answer(listed(db, founder)))) == 1


@pytest.mark.parametrize(
    "wrong",
    [{"link": "javascript:alert(1)"}, {"name": "  "}, {"weight": 4},
     {"day": str(local_day("IN") - timedelta(400))}],
)  # fmt: skip
def test_a_wrong_entry_is_refused(db: Database, founder: User, wrong: dict) -> None:
    with pytest.raises(ValueError):
        add(db, founder, **wrong)


def test_the_expected_days_come_from_the_delays_of_the_past(db: Database, founder: User) -> None:
    fake = FakeData(today=date(2026, 6, 5))
    for n, end in enumerate(month_ends(52)):  # the last is April 2026
        fake.point("in.cpi_yoy", end, 4.0, known_on=end + timedelta(12 + n % 3))
    fake.point("in.cpi_yoy", date(2026, 5, 31), 9.9, known_on=date(2026, 6, 12))
    run = run_capability(db, founder, "macro.release_dates", {"on": "2026-06-05"}, data=fake)
    found = answer(run)
    rows = next(t["rows"] for t in found["tables"] if t["title"].startswith("Expected"))
    cpi = next(r for r in rows if r[0] == "Inflation" and r[1] == "India")
    assert cpi[2:5] == ["2026-05-31", "2026-06-12", "2026-06-14"]
    assert "9.9" not in str(found)


def test_where_only_a_guess_is_saved_the_usual_day_of_the_ministry_is_shown(
    db: Database, founder: User
) -> None:
    # MoSPI's data do not say when a value came out, so the saved day is a late guess.
    fake = FakeData(today=date(2026, 12, 25))
    quarters = [e for e in month_ends(57) if e.month % 3 == 0]
    for name, ends in (
        ("in.cpi_yoy", month_ends(59)),
        ("in.iip_yoy", month_ends(58)),
        ("in.gdp_real_yoy", quarters),
    ):
        fake._points[name] = [
            fake._figure(name, e, 4.0, e + timedelta(20), "month", "%", True) for e in ends
        ]
    given = {"on": "2026-12-25", "country": "IN", "days": 75}
    found = answer(run_capability(db, founder, "macro.release_dates", given, data=fake))
    rows = {r[0]: r[2:] for t in found["tables"] if t["title"].startswith("Expected")
            for r in t["rows"]}  # fmt: skip
    usual = "usual day, not announced"
    assert rows["Inflation"] == ["2026-12-31", "2027-01-12", "2027-01-12", usual]
    assert rows["Factory output, change in a year"][:3] == [
        "2026-11-30",
        "2026-12-28",
        "2026-12-28",
    ]
    assert rows["Growth of the economy"][:3] == ["2026-12-31", "2027-02-28", "2027-02-28"]


def test_a_release_that_is_late_is_marked(db: Database, founder: User) -> None:
    fake = FakeData(today=date(2026, 6, 25))
    for end in month_ends(52):
        fake.point("in.cpi_yoy", end, 4.0, known_on=end + timedelta(12))
    run = run_capability(db, founder, "macro.release_dates", {"on": "2026-06-25"}, data=fake)
    rows = next(t["rows"] for t in answer(run)["tables"] if t["title"].startswith("Expected"))
    assert next(r for r in rows if r[0] == "Inflation")[5] == "should be out, not in the data"
