"""The made-up data obeys the same rules as the real engine: no future, no silent gap."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from finbuzz.data.contracts import DataGap

from .fake_data import FakeData, weekdays

TODAY = date(2024, 12, 31)


@pytest.fixture
def fake() -> FakeData:
    made = FakeData(today=TODAY)
    made.share("UPCO", start=date(2024, 1, 1), closes=[100.0] * 200)
    made.split("UPCO", date(2024, 6, 3), 2)
    return made


def test_a_split_is_corrected_only_once_it_was_known(fake: FakeData) -> None:
    raw = fake.bars("UPCO", date(2024, 1, 1), adjusted=False)
    assert (raw.rows[0].close, raw.last.close) == (100, 50)

    now = fake.bars("UPCO", date(2024, 1, 1))
    assert {r.close for r in now.rows} == {50} and now.rows[0].volume == 2_000_000

    then = fake.bars("UPCO", date(2024, 1, 1), known_on=date(2024, 5, 31))
    assert then.rows[0].close == 100 and then.last.day == date(2024, 5, 31)
    assert fake.actions("UPCO", known_on=date(2024, 5, 31)) == []


def test_a_corrected_figure_is_not_seen_before_its_day(fake: FakeData) -> None:
    end = date(2024, 3, 31)
    fake.figure("UPCO", "revenue", end, 10, known_on=date(2024, 5, 1))
    fake.figure("UPCO", "revenue", end, 9, known_on=date(2024, 9, 1))

    assert [f.value for f in fake.figures("UPCO", known_on=date(2024, 6, 1))] == [10]
    assert [f.value for f in fake.figures("UPCO")] == [9]
    with pytest.raises(DataGap):
        fake.figures("UPCO", known_on=date(2024, 4, 30))


def test_what_was_not_added_is_a_gap(fake: FakeData) -> None:
    asks = [
        lambda: fake.instrument("NOPE"), lambda: fake.find("nope"),
        lambda: fake.bars("UPCO", date(2030, 1, 1)), lambda: fake.series("in.cpi_yoy"),
        lambda: fake.members("NIFTY50"), lambda: fake.news(), lambda: fake.chain("UPCO"),
        lambda: fake.events(date(2024, 1, 1), TODAY), lambda: fake.nav("1", date(2024, 1, 1)),
        lambda: fake.rule("no.such_rule"),
    ]  # fmt: skip
    for ask in asks:
        with pytest.raises(DataGap):
            ask()
    found, gaps = fake.many_bars(["UPCO", "NOPE"], date(2024, 1, 1))
    assert list(found) == ["UPCO"] and gaps["NOPE"].reason_code == "not_found"


def test_past_members_include_a_share_that_is_gone(fake: FakeData) -> None:
    gone = date(2024, 2, 1)
    fake.share("GONE", closes=[50.0] * 60, start=date(2024, 1, 1), delisted_on=gone)
    fake.index("NIFTY50", ["GONE"], since=date(2024, 1, 1), until=gone)
    fake.index("NIFTY50", ["UPCO"], since=date(2024, 1, 1))

    assert {i.symbol for i in fake.members("NIFTY50", date(2024, 1, 15))} == {"GONE", "UPCO"}
    assert [i.symbol for i in fake.members("NIFTY50")] == ["UPCO"]
    assert fake.bars("GONE", date(2024, 1, 1)).last.day == gone


def test_news_and_events_of_the_future_stay_hidden(fake: FakeData) -> None:
    fake.headline("Old", datetime(2024, 5, 1, tzinfo=UTC), "UPCO")
    fake.headline("Later", datetime(2024, 5, 20, tzinfo=UTC), "UPCO")
    fake.event("results", date(2024, 5, 25), symbol="UPCO", known_on=date(2024, 5, 10))
    fake.event("dividend", date(2024, 5, 26), symbol="UPCO")
    seen, span = date(2024, 5, 15), (date(2024, 5, 1), date(2024, 6, 1))

    assert [n.title for n in fake.news(["UPCO"], days=30, known_on=seen)] == ["Old"]
    assert fake.news(["OTHER"], days=30, known_on=seen) == []
    assert [e.kind for e in fake.events(*span, known_on=seen)] == ["results"]
    assert len(fake.events(*span)) == 2


def test_an_option_chain_keeps_put_call_parity(fake: FakeData) -> None:
    fake.options("NIFTY50", date(2024, 5, 1), 22000, date(2024, 5, 30), [21900, 22000])
    chain = fake.chain("NIFTY50")
    call, put = (next(c for c in chain.contracts if c.kind == k and c.strike == 21900)
                 for k in ("call", "put"))  # fmt: skip
    assert call.close - put.close == pytest.approx(100, abs=0.02)


def test_holidays_have_no_prices() -> None:
    fake = FakeData(today=TODAY)
    fake.holiday(date(2024, 1, 26))
    fake.share("UPCO", start=date(2024, 1, 22), days=6)
    days = [r.day for r in fake.bars("UPCO", date(2024, 1, 1)).rows]
    assert date(2024, 1, 26) not in days and len(days) == 6
    assert fake.trading_days(date(2024, 1, 22), date(2024, 1, 29)) == days[:5]
    assert weekdays(date(2024, 1, 27), 1) == [date(2024, 1, 29)]
