"""A rate that its own index does not give is not used. Made-up values, unless said otherwise."""

from __future__ import annotations

from datetime import date, timedelta

from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.finance import economy as sums

from .market_data import run_on_last_day as run_capability
from .test_macro_board import economy, month_ends
from .test_market_breadth import answer

SEP, OCT = date(2026, 9, 30), date(2026, 10, 31)
# Index levels and rates as the statistics ministry gave them in a reply saved on 24 Dec 2026.
INDEX = {(2025, 9): 116.5, (2025, 10): 111.6, (2026, 9): 123.8, (2026, 10): 126.3}
RATES = [(SEP, 6.3), (OCT, 13.2)]


def test_a_large_step_that_the_index_gives_is_not_in_doubt() -> None:
    assert sums.doubts(RATES, [INDEX], step=5) == []


def test_a_rate_that_no_index_gives_is_in_doubt() -> None:
    (doubt,) = sums.doubts([(SEP, 6.3), (OCT, 26.3)], [INDEX], step=5)
    assert (doubt.end, doubt.value, round(doubt.worked, 1)) == (OCT, 26.3, 13.2)


def test_one_of_two_bases_is_enough_to_bear_a_rate_out() -> None:
    other = {(2025, 10): 100.0, (2026, 10): 104.0}
    assert sums.doubts([(OCT, 4.0)], [INDEX, other], step=5) == []
    (doubt,) = sums.doubts([(OCT, 8.0)], [INDEX, other], step=5)
    assert round(doubt.worked, 1) == 4.0  # the nearest of the two


def test_without_an_index_only_a_newest_step_that_is_too_large_is_in_doubt() -> None:
    rates = [(date(2026, 7, 31), 4.0), (date(2026, 8, 31), 11.0), (SEP, 6.0), (OCT, 13.2)]
    (doubt,) = sums.doubts(rates, [], step=5)
    assert (doubt.end, doubt.before, doubt.worked) == (OCT, 6.0, None)
    assert sums.doubts(rates[:3], [{}], step=5) == []  # 11 to 6 is exactly the limit, not over it
    assert sums.doubts(rates[:1], [], step=5) == []


def output(rate: float, index_now: float | None) -> object:
    """The board's made-up economy with factory output: 6% a month ago, `rate` now."""
    fake = economy()
    ends = month_ends(43)  # the last is July 2025, published 12 August
    for end in ends[:-1]:
        fake.point("in.iip_yoy", end, 6.0, known_on=end + timedelta(12))
    fake.point("in.iip_yoy", ends[-1], rate, known_on=ends[-1] + timedelta(12))
    if index_now is not None:
        for end, level in ((date(2024, 7, 31), 100.0), (ends[-1], index_now)):
            fake.point("in.iip_index_2022_23", end, level, known_on=end + timedelta(12), unit="")
    return fake


def board(db: Database, founder: User, fake) -> tuple[dict, dict]:
    run = run_capability(db, founder, "macro.board", {}, data=fake)
    return run, answer(run)


def test_the_board_says_looks_wrong_and_uses_the_value_before(db: Database, founder: User) -> None:
    run, found = board(db, founder, output(rate=13.2, index_now=106.0))
    shown = found["data"]["figures"]["in.iip_yoy"]
    assert (shown["value"], shown["period"]) == (6.0, "2025-06-30")
    assert run["result"]["status"] == "partial"
    said = " ".join(found["notes"])
    assert "Looks wrong, not used" in said and "13.2%" in said and "6.0%" in said
    assert not any(f["value"] == 13.2 for f in found["facts"])


def test_the_board_refuses_a_jump_that_nothing_bears_out(db: Database, founder: User) -> None:
    _, found = board(db, founder, output(rate=13.2, index_now=None))
    assert found["data"]["figures"]["in.iip_yoy"]["value"] == 6.0
    assert "Looks wrong, not used" in " ".join(found["notes"])


def test_the_board_keeps_a_jump_the_index_gives_and_says_why(db: Database, founder: User) -> None:
    _, found = board(db, founder, output(rate=13.2, index_now=113.2))
    assert found["data"]["figures"]["in.iip_yoy"]["value"] == 13.2
    said = " ".join(found["notes"])
    assert "looks wrong" not in said.lower()
    assert "113.2" in said and "100" in said  # the two index levels behind the figure


def test_a_spike_that_nothing_can_check_stays_refused_when_the_next_month_arrives() -> None:
    aug, sep = date(2026, 8, 31), SEP
    (doubt,) = sums.doubts([(aug, 4.0), (sep, 26.3), (OCT, 4.5)], [], step=5)
    assert (doubt.end, doubt.value) == (sep, 26.3)
    # A new level that the next month repeats is taken: two values bear each other out.
    assert sums.doubts([(aug, 4.0), (sep, 26.3), (OCT, 25.9)], [], step=5) == []


def test_the_board_says_when_nothing_could_check_the_newest_value(db, founder) -> None:
    _, found = board(db, founder, output(rate=6.5, index_now=None))
    assert found["data"]["figures"]["in.iip_yoy"]["value"] == 6.5
    assert "No index of the source can check the newest" in " ".join(found["notes"])


def test_an_older_value_refused_without_an_index_is_not_blamed_on_one(db, founder) -> None:
    fake = economy()
    ends = month_ends(43)
    for number, end in enumerate(ends):
        rate = 26.3 if number == 40 else 6.0
        fake.point("in.iip_yoy", end, rate, known_on=end + timedelta(12))
    _, found = board(db, founder, fake)
    said = " ".join(found["notes"])
    assert "1 earlier value of" in said and "gives another figure" not in said
