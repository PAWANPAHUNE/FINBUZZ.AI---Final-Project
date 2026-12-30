# ruff: noqa: F811
"""Episodic pivots and the study of big moves, on moves put there by hand."""

from __future__ import annotations

from datetime import date

import pytest

from finbuzz import sandbox
from finbuzz.data.contracts import Bar
from finbuzz.upstream import source
from finbuzz.web.typed import Unclear

from .fake_data import FakeData, weekdays
from .memory_help import home  # noqa: F401
from .research_help import do, rows, typed, world  # noqa: F401

pytestmark = [
    pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox"),
    pytest.mark.skipif(not source.HOME.is_dir(), reason="the original skills are not here"),
]
DAYS = weekdays(date(2024, 1, 1), 400)
LAST = DAYS[-1].isoformat()


def quiet(price: float = 200.0) -> list[Bar]:
    return [Bar(day=d, open=price, high=price * 1.01, low=price * 0.99, close=price, volume=1e6)
            for d in DAYS]  # fmt: skip


def moved(bars: list[Bar], at: int, close: float, **more) -> list[Bar]:
    """The price jumps on day `at` and stays there."""
    day = {"open": close * 0.98, "high": close * 1.002, "low": close * 0.97, "close": close,
           "volume": 6e6, **more}  # fmt: skip
    later = {"open": close, "high": close * 1.01, "low": close * 0.99, "close": close}
    return [*bars[:at], bars[at].model_copy(update=day),
            *(b.model_copy(update=later) for b in bars[at + 1 :])]  # fmt: skip


@pytest.fixture
def market() -> FakeData:
    fake = FakeData(today=date(2025, 12, 1))
    fake.bars_of("M&M", moved(quiet(), 397, 220))
    fake.bars_of("CALM", quiet())
    return fake


def pivot(do, market, events: str, **more) -> dict:
    held = typed("screens.episodic_pivot", "events", events)
    run = do("screens.episodic_pivot", {"events": held, "on": LAST, **more}, data=market)
    assert run["result"]["payload"], run["reason"]
    return run


def test_the_score_adds_up_as_the_table_of_the_original_says(do, market):
    run = pivot(do, market, f"M&M, {DAYS[397]}, results, record quarter")
    [row] = rows(run, "Events, best first")
    # Kind: (88 for results + 6 for the word record) x 0.35 = 32.9. Move of 10%: 10, gap of 7.8%:
    # 4, close near the high: 4, a range of only 3.5%: 0, so 18. Volume 6 times: 17. Quiet: 8.
    # Money: 220 x 6 million is 132 crore, 26 crore in the scale: 10. Risk 3%: 5.
    assert row[4] == pytest.approx(32.9 + 18 + 17 + 8 + 10 + 5, abs=0.01)
    assert row[2] == "strong on its first day" and row[6] == pytest.approx(10)
    assert "usual upper limit" not in row[12]
    assert row[9] == pytest.approx(220 * 0.97)


def test_an_event_without_a_trading_day_yet_is_left_out(do, market):
    run = pivot(do, market, f"M&M, 2025-08-20, results\nCALM, {DAYS[390]}, order, small one")
    [row] = rows(run, "Events, best first")
    assert row[0] == "CALM" and row[2] in ("the price has not moved yet", "does not fit")
    assert any("no trading day since" in r[1] for r in rows(run, "Left out and why"))


def test_a_typed_event_that_can_mean_two_things_is_asked_about():
    [full] = typed("screens.episodic_pivot", "events", "INFY | 2025-11-03 | results | up, a lot")
    assert full == {"symbol": "INFY", "day": "2025-11-03", "kind": "results", "what": "up, a lot"}
    with pytest.raises(Unclear, match="|"):
        typed("screens.episodic_pivot", "events", "INFY yesterday good")


STUDY = {"on": LAST, "years": 1}


def test_a_move_counts_once_and_its_later_result_is_right(do, market):
    after = quiet()
    after[300:] = moved(quiet(), 300, 250)[300:]
    after[305:] = moved(quiet(), 305, 275, volume=1e6)[305:]
    market.bars_of("JUMP", after)
    run = do("screens.big_movers", {**STUDY, "symbols": ["JUMP", "CALM"]}, data=market)
    assert run["result"]["payload"], run["reason"]
    [rise] = rows(run, "What came after, each move counted once")
    # From 200 to 250 is 25%. Five days later it stands at 275, 10% more.
    assert rise[:5] == ["rise", 1, 1, 100, 10]
    [new] = rows(run, "Newest moves")
    assert new[:4] == ["JUMP", DAYS[300].isoformat(), "rise", 25] and new[5] == 10
    assert sum(r[3] for r in rows(run, "Groups of the original, every day above the limit counted"
                                  )) >= 5  # fmt: skip


def test_a_split_is_not_a_big_move(do, market):
    market.split("CALM", DAYS[300], 5)
    run = do("screens.big_movers", {**STUDY, "symbols": ["CALM"]}, data=market)
    assert run["result"]["payload"]["headline"].startswith("No share of the list moved 20%")
