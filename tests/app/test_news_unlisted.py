"""Without a list of company dates nobody knows who reported. That is said, never "nobody did"."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from finbuzz.data.contracts import DataGap, Listed
from finbuzz.data.dates import SAVE_IT

from .fake_data import FakeData, weekdays
from .market_data import START, small_market
from .service_help import run_capability
from .test_news import answer

NOTE = f"No list of company dates is saved for those days, so there may be more. {SAVE_IT}."


class Unlisted(FakeData):
    """What the data service says on a fresh installation: nothing for days gone by, and a gap
    for days to come."""

    def events(self, start: date, end: date, **more) -> Listed:
        if end > self.today:
            raise DataGap("no_events", f"nobody could say what happens. {SAVE_IT}")
        return Listed(list(super().events(start, end, **more)), (NOTE,))


@pytest.fixture
def fake() -> FakeData:
    held = small_market(data=Unlisted(today=weekdays(START, 420)[-1]))
    held._events = []
    return held


def given(fake: FakeData, **more) -> dict:
    return {"symbols": ["IT0"], "on": str(fake.today), **more}


@pytest.mark.parametrize("name", ["news.reactions", "news.drift"])
def test_unknown_results_days_are_a_gap_with_what_to_do(db, founder, fake, name) -> None:
    run = run_capability(db, founder, name, given(fake), data=fake)
    assert run["result"]["status"] == "missing"
    assert run["result"]["reason_code"] == "no_results_days"
    assert "Get today's files now" in run["reason"] and "Results day" in run["reason"]
    assert "nseindia.com" not in run["reason"], "nobody is sent to fetch a file by hand"
    assert "Data page" not in run["reason"]


@pytest.mark.parametrize("name", ["news.reactions", "news.drift"])
def test_a_results_day_of_your_own_is_read_and_named(db, founder, fake, name) -> None:
    day = fake.today - timedelta(70)
    held = answer(run_capability(
        db, founder, name, given(fake, results_day=str(day), least_gap=50)
        if name == "news.drift" else given(fake, results_day=str(day)), data=fake))  # fmt: skip
    assert f"{day:%d %b %Y}" in held["headline"] and " days" not in held["headline"]


def test_a_known_results_day_is_graded_and_the_hole_is_said(db, founder, fake) -> None:
    fake.event("results", fake.today - timedelta(7), "Results", "IT0")
    held = answer(run_capability(db, founder, "news.reactions", given(fake), data=fake))
    said = " ".join(held["notes"])
    assert "there may be more" in said and "Data page" not in said


@pytest.mark.parametrize("name", ["market.morning_brief", "market.closing_review"])
def test_a_brief_counts_no_dates_that_nobody_could_name(db, founder, fake, name) -> None:
    held = answer(run_capability(db, founder, name, given(fake), data=fake))
    labels = [f["label"] for f in held["facts"]]
    assert not [x for x in labels if x.startswith("Dates") or x == "Of these new"]
    assert not [x for x in labels if x.startswith("Events")]  # There is no news source either.
