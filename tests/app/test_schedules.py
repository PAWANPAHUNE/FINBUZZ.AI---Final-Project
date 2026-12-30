"""Jobs that run by themselves: none missed, none twice, whatever the clock does."""

from __future__ import annotations

import importlib
import threading
from datetime import date, datetime, time, timedelta

import psycopg
import pytest

from finbuzz.core.db import Database
from finbuzz.data.contracts import DataGap
from finbuzz.data.order import INDIA
from finbuzz.harness import forget, kinds, runs
from finbuzz.services import kit
from finbuzz.services.registry import all_capabilities
from finbuzz.workflows import schedules

from .conftest import HOME, member
from .fake_data import FakeData

MON, WED = date(2026, 3, 2), date(2026, 3, 4)
FIRST = datetime(2026, 3, 2, 7, 0, tzinfo=INDIA)
HOLIDAY = date(2026, 3, 5)


class Job(kit.Given):
    on: date
    late: bool = False


@pytest.fixture(autouse=True)
def job(monkeypatch):
    held = kit.Capability(
        id="test.job", service="Market Intelligence", title="A job", does="Does it", takes=Job,
        run=lambda ctx, given: kit.Answer(headline=str(given.on)),
    )  # fmt: skip
    monkeypatch.setitem(all_capabilities(), "test.job", held)
    monkeypatch.setattr(
        schedules, "JOBS",
        {"morning": schedules.Job("morning", "Morning", "test.job", time(8, 30), False)},
    )  # fmt: skip


def market(today: date = date(2026, 3, 31)) -> FakeData:
    """Prices up to `today`, one holiday, on the usual weekdays."""
    fake = FakeData(today=today)
    fake.holiday(HOLIDAY)
    days = list(fake.trading_days(date(2026, 1, 1), today))
    fake.share("NIFTY50", start=days[0], days=len(days), kind="index")
    return fake


@pytest.fixture
def person(settings):
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


@pytest.fixture
def on(person, founder):
    schedules.switch(person, founder, "morning", on=True, now=FIRST)
    return founder


def at(day: date, hour: int = 8, minute: int = 31) -> datetime:
    return datetime.combine(day, time(hour, minute), INDIA)


def marks(db, user) -> dict[date, str]:
    with db.space(user.tenant_id) as conn:
        rows = conn.execute(
            "SELECT day, status, is_late FROM schedule_days WHERE NOT is_void ORDER BY day"
        ).fetchall()
    return {r["day"]: "late" if r["is_late"] else r["status"] for r in rows}


def tick(db, now, data=None):
    held = data or market(now.astimezone(INDIA).date() - timedelta(1))
    return schedules.tick(db, now, lambda *_: held)


def test_everything_is_off_until_a_person_switches_it_on(db, person, founder) -> None:
    assert not schedules.listing(person, founder)[0]["is_on"]
    assert tick(db, at(MON)) == []
    with pytest.raises(psycopg.errors.RaiseException, match="only a person"):
        schedules.switch(db, founder, "morning", on=True)


def test_ten_market_days_with_a_holiday_give_ten_runs(db, on) -> None:
    now = FIRST
    while now < at(date(2026, 3, 16), 9):
        tick(db, now)
        now += timedelta(minutes=47)
    days = list(market().trading_days(MON, date(2026, 3, 13)))
    days.append(date(2026, 3, 16))
    held = marks(db, on)
    assert HOLIDAY not in held and len(days) == 10
    assert held == dict.fromkeys(days, "ran")
    assert len(runs.recent(db, on)) == 10


def test_after_a_sleep_the_newest_runs_once_and_says_it_is_late(db, on) -> None:
    tick(db, at(MON))
    started = tick(db, at(date(2026, 3, 9), 11))
    assert len(started) == 1 and tick(db, at(date(2026, 3, 9), 12)) == []
    held = marks(db, on)
    assert held.pop(date(2026, 3, 9)) == "late" and held.pop(MON) == "ran"
    assert held == dict.fromkeys(
        market().trading_days(date(2026, 3, 3), date(2026, 3, 6)), "missed"
    )
    given = runs.read(db, on, started[0])["input"]["given"]
    assert given == {"on": "2026-03-09", "late": True}


def test_deleting_the_run_of_a_day_starts_no_second_one(db, person, on, owner) -> None:
    [run] = tick(db, at(MON))
    owner.execute("UPDATE runs SET status = 'done'")
    assert forget.run(person, on, run)
    assert tick(db, at(MON, 9)) == [] and marks(db, on) == {MON: "ran"}
    [day] = schedules.listing(person, on)[0]["days"]
    assert day["run_id"] is None and day["status"] == "ran"


def test_two_workers_at_the_same_moment_start_one_run(db, on) -> None:
    gate, made = threading.Barrier(4), []

    def one() -> None:
        gate.wait()
        made.extend(tick(db, at(MON)))

    threads = [threading.Thread(target=one) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(made) == 1 and len(runs.recent(db, on)) == 1


def test_a_crash_between_the_run_and_its_mark_leaves_neither(db, on, monkeypatch) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(schedules, "_mark", lambda *_: 1 / 0)
        assert tick(db, at(MON)) == []
    assert runs.recent(db, on) == [] and marks(db, on) == {}
    assert len(tick(db, at(MON, 8, 40))) == 1


def test_a_source_that_is_down_delays_the_job_and_loses_nothing(db, on) -> None:
    class Down(FakeData):
        def trading_days(self, *_, **__):
            raise DataGap("source_down", "no holidays")

    assert tick(db, at(MON), Down()) == [] and marks(db, on) == {}
    assert len(tick(db, at(MON, 9))) == 1


def test_a_clock_that_ran_ahead_uses_up_no_real_day(db, on) -> None:
    """The computer says 11 March while the last price is of 27 February."""
    real = market(date(2026, 2, 27))
    assert len(tick(db, at(date(2026, 3, 11)), real)) == 1
    assert len(tick(db, at(MON), real)) == 1
    now = at(MON)
    while now < at(date(2026, 3, 11), 9):
        tick(db, now)
        now += timedelta(hours=3)
    days = market().trading_days(MON, date(2026, 3, 11))
    assert marks(db, on) == dict.fromkeys(days, "ran")


def test_a_clock_that_goes_back_doubles_no_day_that_really_came(db, on) -> None:
    held = market(date(2026, 3, 3))
    assert len(tick(db, at(WED), held)) == 1
    assert tick(db, at(MON, 9), held) == []
    assert tick(db, at(WED), held) == []
    assert marks(db, on)[WED] == "ran"


def test_switching_on_starts_nothing_for_the_past(db, person, founder) -> None:
    schedules.switch(person, founder, "morning", on=True, now=at(MON, 9))
    assert tick(db, at(MON, 10)) == []
    schedules.switch(person, founder, "morning", on=False, now=at(MON, 11))
    assert tick(db, at(WED)) == []
    schedules.switch(person, founder, "morning", on=True, now=at(WED, 9))
    assert tick(db, at(WED, 10)) == [] and marks(db, founder) == {}


def test_a_special_trading_day_on_a_sunday_counts(db, person, founder) -> None:
    sunday = date(2026, 11, 8)
    schedules.switch(person, founder, "morning", on=True, now=at(date(2026, 11, 7)))

    class Muhurat(FakeData):
        def trading_days(self, start, end, *, market="IN"):
            return [d for d in (date(2026, 11, 6), sunday) if start <= d <= end]

    assert len(tick(db, at(sunday), Muhurat(today=date(2026, 11, 6)))) == 1


def test_each_user_has_their_own_switches(db, settings, owner, on) -> None:
    other = member(settings, owner, "other@example.com")
    tick(db, at(MON))
    assert len(runs.recent(db, on)) == 1 and runs.recent(db, other) == []
    assert marks(db, other) == {}


def test_a_job_that_fails_does_not_stop_the_others(db, person, on, monkeypatch) -> None:
    monkeypatch.setitem(
        schedules.JOBS, "broken", schedules.Job("broken", "Broken", "no.such", time(8), False)
    )
    schedules.switch(person, on, "broken", on=True, now=FIRST)
    assert len(tick(db, at(MON))) == 1


def test_the_page_and_the_api_switch_a_job(asha, client) -> None:
    assert "Morning: off" in asha.get("/schedules").text
    sent = asha.post("/schedules/morning", data={"at": "08:45", "on": "true"},
                     headers={"Origin": HOME})  # fmt: skip
    assert sent.status_code == 303
    held = asha.get("/api/schedules").json()["schedules"][0]
    assert held["is_on"] and held["at"].startswith("08:45")
    off = asha.put("/api/schedules/morning", json={"on": False}, headers={"Origin": HOME})
    assert off.json() == {"ok": True}
    assert not asha.get("/api/schedules").json()["schedules"][0]["is_on"]
    assert asha.put("/api/schedules/nope", json={"on": True},
                    headers={"Origin": HOME}).status_code == 404  # fmt: skip
    assert client.get("/api/schedules").status_code == 401


def test_the_worker_starts_everything_that_watches() -> None:
    """The worker finds the watchers by name, so a wrong name must fail here and not at night."""
    assert "finbuzz.workflows.schedules" in kinds.WATCHERS
    assert all(callable(importlib.import_module(name).watch) for name in kinds.WATCHERS)


def test_a_job_on_the_days_prices_is_not_run_before_they_are_final(
    db, person, founder, monkeypatch
) -> None:
    """Set for ten in the morning, it would read the day before and use up the day."""
    monkeypatch.setitem(
        schedules.JOBS, "evening",
        schedules.Job("evening", "Evening", "test.job", time(17, 30), True),
    )  # fmt: skip
    schedules.switch(person, founder, "evening", on=True, at=time(10), now=at(MON, 9))
    for hour, minute in ((10, 1), (14, 5), (16, 29)):
        assert schedules.tick(db, at(MON, hour, minute), lambda *_: market(MON)) == []
    assert len(schedules.tick(db, at(MON, 16, 31), lambda *_: market(MON))) == 1
    held = next(j for j in schedules.listing(person, founder) if j["name"] == "evening")
    assert held["at"] == time(10) and held["earliest"] == "16:30"


def test_the_page_says_when_a_job_on_the_days_prices_can_run(asha, monkeypatch) -> None:
    monkeypatch.setitem(
        schedules.JOBS, "evening",
        schedules.Job("evening", "Evening", "test.job", time(17, 30), True),
    )  # fmt: skip
    assert "so it runs no earlier than 16:30" in asha.get("/schedules").text


def test_a_job_switched_off_while_prices_are_read_does_not_start(db, person, on) -> None:
    class Slow(FakeData):
        """The switch goes off while the program waits for the prices."""

        def bars(self, *args, **more):
            schedules.switch(person, on, "morning", on=False, now=at(MON, 8, 31))
            return super().bars(*args, **more)

    fake = Slow(today=MON)
    fake.__dict__.update(market(MON).__dict__)
    assert schedules.tick(db, at(MON), lambda *_: fake) == []
    assert marks(person, on) == {}
