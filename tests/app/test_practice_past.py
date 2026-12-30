"""The door of a replay: whatever is asked, no answer knows more than its evening. No database."""

from __future__ import annotations

import inspect
from datetime import UTC, date, datetime, time, timedelta

import pytest

from finbuzz.data.contracts import Bar, Data, DataGap, Slot
from finbuzz.quant.practice.past import Hidden, Past, Share
from finbuzz.services import saving

from .fake_data import FakeData, weekdays

START = date(2015, 1, 1)
DAYS = weekdays(START, 400)
D = 300
DAY = DAYS[D]
LATER = DAYS[D + 3]


def world(planted: bool) -> FakeData:
    """Two worlds with one past. In the planted one everything goes another way from LATER on."""
    fake = FakeData(today=DAYS[-1])
    rows = [Bar(day=d, open=100, high=101, low=99, close=100, volume=1e6) for d in DAYS]
    if planted:
        rows = [r if r.day < LATER else r.model_copy(update={
            "open": 900, "high": 990, "low": 890, "close": 950}) for r in rows]  # fmt: skip
    for symbol in ("ONE", "TWO", "NIFTY50"):
        fake.bars_of(symbol, rows)
    fake.index("NIFTY50", ["ONE"], since=DAYS[0])
    fake.headline("Old news", datetime.combine(DAYS[D - 1], time(9), UTC), "ONE")
    fake.event("results", DAYS[D + 5], "Results of ONE", "ONE", known_on=DAYS[D - 5])
    fake.figure("ONE", "revenue", DAYS[D - 90], 5e9, known_on=DAYS[D - 60])
    fake.point("in.cpi_yoy", DAYS[D - 40], 4.8, known_on=DAYS[D - 30])
    fake.fund("FUND", [10.0] * 400, DAYS[0])
    if planted:
        fake.split("TWO", DAYS[D + 8], 2)
        fake.dividend("ONE", DAYS[D + 1], 7)
        fake.index("NIFTY50", ["TWO"], since=LATER)
        fake.headline("New news", datetime.combine(LATER, time(9), UTC), "ONE")
        fake.event("results", DAYS[D + 4], "Moved", "ONE", known_on=DAYS[D + 1])
        fake.figure("ONE", "revenue", DAYS[D - 90], 1e9, known_on=DAYS[D + 1])
        fake.point("in.cpi_yoy", DAYS[D - 10], 9.9, known_on=DAYS[D + 2])
        fake.options("ONE", LATER, 950, DAYS[D + 30], [900, 1000])
        begins = datetime.combine(LATER, time(9, 15), saving.ZONES["IN"])
        fake.slots_of("ONE", [Slot(start=begins, open=9, high=9, low=9, close=9, volume=1)])
        fake.bars_of("NEW", [r for r in rows if r.day >= LATER])
        gone = fake._instruments["IN", "ONE"]
        fake._instruments["IN", "ONE"] = gone.model_copy(update={"delisted_on": DAYS[D + 60]})
    return fake


FAR = DAYS[-1]
ASKED = {
    "bars": lambda d: d.bars("ONE", START, FAR),
    "bars without an end": lambda d: d.bars("ONE", START),
    "bars, real": lambda d: d.bars("TWO", START, FAR, adjusted=False),
    "bars as known later": lambda d: d.bars("TWO", START, FAR, known_on=FAR),
    "many bars": lambda d: d.many_bars(["ONE", "TWO", "NEW"], START, FAR),
    "only later bars": lambda d: d.many_bars(["ONE"], LATER, FAR),
    "actions": lambda d: (d.actions("ONE"), d.actions("TWO", known_on=FAR)),
    "members": lambda d: (d.members("NIFTY50"), d.members("NIFTY50", FAR)),
    "instrument": lambda d: d.instrument("ONE"),
    "an instrument of later": lambda d: d.instrument("NEW"),
    "find": lambda d: d.find("made up"),
    "find on this computer": lambda d: d.find_here("made up"),
    "known on this computer": lambda d: sorted(d.known(["ONE", "NEW", "NOBODY"])),
    "news": lambda d: (d.news(["ONE"], days=200), d.news(["ONE"], days=200, known_on=FAR)),
    "events": lambda d: (d.events(START, FAR), d.events(START, FAR, known_on=FAR)),
    "figures": lambda d: (d.figures("ONE"), d.figures("ONE", known_on=FAR)),
    "series": lambda d: d.series("in.cpi_yoy", known_on=FAR),
    "nav": lambda d: d.nav("FUND", START, FAR, known_on=FAR),
    "chain": lambda d: d.chain("ONE", LATER),
    "newest chain": lambda d: d.chain("ONE", known_on=FAR),
    "minutes": lambda d: d.minutes("ONE", LATER),
    "by source": lambda d: d.by_source("ONE", START, FAR),
    "search": lambda d: d.search("ONE"),
}


def said(ask, data) -> str:
    try:
        return repr(ask(data))
    except DataGap as gap:
        return f"gap {gap.reason_code}: {gap.reason}"


@pytest.mark.parametrize("name", ASKED)
def test_no_answer_changes_with_what_came_later(name: str) -> None:
    ask = ASKED[name]
    before, after = (said(ask, Past(world(planted), DAY)) for planted in (False, True))
    assert before == after


def test_the_test_has_teeth() -> None:
    """Without the door nearly every one of these answers changes."""
    changed = [n for n, ask in ASKED.items() if said(ask, world(False)) != said(ask, world(True))]
    assert set(ASKED) - set(changed) <= {"nav", "search"}


def test_the_door_has_an_answer_for_every_question_of_the_data() -> None:
    """A question that `Data` learns later fails here until somebody writes what it may tell."""
    asked = {n for n, f in inspect.getmembers(Data, inspect.isfunction) if not n.startswith("_")}
    for door in (Past, Hidden):
        assert asked <= {n for n in dir(door) if not n.startswith("_")}, door


def test_a_split_that_its_source_names_later_is_known_once_the_price_shows_it() -> None:
    fake = world(False)
    rows = fake._rows["IN", "ONE"]
    fake.bars_of("ONE", [r if r.day < DAY else r.model_copy(update={
        "open": 50, "high": 50.5, "low": 49.5, "close": 50}) for r in rows])  # fmt: skip
    fake._act("split", "ONE", DAYS[D + 2], 2, "IN")
    assert [(a.ex_day, a.value) for a in Past(fake, DAY).actions("ONE")] == [(DAY, 2)]
    assert not Past(fake, DAYS[D - 1]).actions("ONE")


def test_a_note_about_later_or_about_today_is_dropped() -> None:
    past = Past(world(False), DAY)
    kept = f"Splits are known up to {DAYS[D - 1]:%d %b %Y}."
    late = f"ONE is called UNO since {LATER:%d %b %Y}."
    assert past._notes([kept, late, "ONE is now called UNO."]) == (kept,)


def test_the_rule_of_that_evening_counts_and_todays_where_the_book_does_not_reach() -> None:
    fake = world(False)
    fake.set_rule("fee.old", 1, start=START, end=LATER)
    fake.set_rule("fee.old", 2, start=LATER + timedelta(1))
    fake.set_rule("fee.new", 3, start=LATER)
    past = Past(fake, DAY)
    assert past.rule("fee.old").value == 1 and past.rule("fee.new").value == 3
    with pytest.raises(DataGap):
        past.rule("fee.new", DAY)


# Hidden


SHIFT = timedelta(7 * 4000)
SHARES = {"A": Share("ONE", "One Limited", 0.5), "NIFTY50": Share("NIFTY50", "NIFTY50", 1.0)}


def test_a_hidden_door_names_neither_a_share_nor_a_time() -> None:
    hidden = Hidden(Past(world(True), DAY), SHIFT, SHARES)
    asked = [hidden.bars("A", START + SHIFT), hidden.instrument("A"), hidden.members("NIFTY50"),
             hidden.actions("A"), hidden.trading_days(DAY + SHIFT, FAR + SHIFT)]  # fmt: skip
    held = asked[0].source
    assert held.dataset == "prices of a hidden replay" and not held.hash
    # When it was fetched is a time of today and tells nothing.
    text = repr(asked).replace(repr(held.retrieved_at), "")
    for real in ("ONE", "One", "2015", "2016", f"{DAY.year}"):
        assert real not in text.replace("NIFTY50", "")
    assert asked[0].last.close == 50 and asked[0].last.day == DAY + SHIFT
    for ask in (lambda: hidden.bars("ONE", START + SHIFT), lambda: hidden.instrument("ONE")):
        with pytest.raises(DataGap) as gap:
            ask()
        assert "not in this replay" in gap.value.reason
    for ask in (lambda: hidden.news(["A"]), lambda: hidden.find_here("ONE")):
        with pytest.raises(DataGap):
            ask()
    assert hidden.known(["A", "ONE"]) == {"A"}


class Broken:
    """Data that refuses everything, and says of which share and which day."""

    def __getattr__(self, name: str):
        def refuse(*_: object, **__: object):
            raise DataGap("no_holiday_list", f"nothing of ONE from {DAY:%d %b %Y} on is known")

        return refuse


HIDDEN_ASKS = {
    "bars": lambda d: d.bars("A", START + SHIFT),
    "instrument": lambda d: d.instrument("A"),
    "members": lambda d: d.members("NIFTY50"),
    "actions": lambda d: d.actions("A"),
    "trading days": lambda d: d.trading_days(DAY + SHIFT, FAR + SHIFT),
    "rule": lambda d: d.rule("trading.settlement", DAY + SHIFT),
}


@pytest.mark.parametrize("name", HIDDEN_ASKS)
def test_a_refusal_of_a_hidden_door_names_neither_a_share_nor_a_time(name: str) -> None:
    class Door(Past):
        def many_bars(self, symbols, *_: object, **__: object):
            return {}, {s: DataGap("no_prices", f"no {s} on {DAY}") for s in symbols}

    with pytest.raises(DataGap) as gap:
        HIDDEN_ASKS[name](Hidden(Door(Broken(), DAY), SHIFT, SHARES))
    assert "ONE" not in gap.value.reason and f"{DAY.year}" not in gap.value.reason
    assert gap.value.reason_code in ("no_holiday_list", "no_prices")


def test_the_clock_stands_at_the_evening_only_inside() -> None:
    real = saving.now("IN")
    with saving.at_evening(datetime.combine(DAY, time(20), saving.ZONES["IN"])):
        assert saving.local_day("IN") == DAY and saving.local_day("US") == DAY
        assert saving.clock("IN") >= real
    assert saving.now("IN") >= real
