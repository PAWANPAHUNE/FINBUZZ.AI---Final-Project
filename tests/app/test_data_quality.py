"""Planted faults in prices, and one clean run that must stay clean."""

from __future__ import annotations

from datetime import date

import pytest

from finbuzz.data import panel, quality
from finbuzz.data.contracts import Bar

from .fake_data import FakeData, weekdays

START = date(2025, 1, 1)


def _rows(closes: list[float]) -> list[Bar]:
    days = weekdays(START, len(closes))
    return [
        Bar(day=d, open=c, high=c * 1.01, low=c * 0.99, close=c, volume=1000 + n)
        for n, (d, c) in enumerate(zip(days, closes, strict=True))
    ]


def _kinds(rows: list[Bar], open_days: list[date] | None = None) -> set[str]:
    return {f.kind for f in quality.judge(rows, open_days or [r.day for r in rows]).faults}


def test_good_prices_have_no_fault():
    data = FakeData(today=date(2025, 12, 31))
    data.share("UPCO", start=START, days=200, wiggle=1.5)
    rows = data.bars("UPCO", START).rows
    judged = quality.judge(rows, data.trading_days(START, rows[-1].day))
    assert judged.verdict == "good" and judged.coverage == 1


@pytest.mark.parametrize(
    "wrong",
    [{"close": -1}, {"high": 90}, {"volume": -5}, {"close": 150}, {"open": float("nan")}],
)
def test_a_price_no_day_can_have_is_serious(wrong):
    rows = _rows([100] * 3 + [101])
    rows[1] = rows[1].model_copy(update=wrong)
    judged = quality.judge(rows, [r.day for r in rows])
    assert "impossible" in {f.kind for f in judged.faults} and judged.verdict == "do not use"


def test_one_day_twice_and_days_out_of_order():
    rows = _rows([100, 101, 102, 103])
    assert "double" in _kinds([*rows[:2], rows[1], *rows[2:]])
    assert "order" in _kinds([rows[1], rows[0], rows[2]])


@pytest.mark.parametrize(("after", "kind"), [(50.4, "split"), (20.3, "split"), (201, "split"),
                                             (70, "move"), (130, "move")])  # fmt: skip
def test_a_jump_like_a_split_is_told_from_a_large_move(after, kind):
    assert _kinds(_rows([100, 100.5, after, after * 1.01])) == {kind}


def test_a_split_that_was_corrected_leaves_no_jump():
    data = FakeData(today=date(2025, 12, 31))
    data.share("UPCO", start=START, days=60, wiggle=0.5)
    data.split("UPCO", weekdays(START, 31)[-1], 5)
    corrected, raw = (data.bars("UPCO", START, adjusted=a).rows for a in (True, False))
    assert not quality.jumps(corrected)
    assert [f.kind for f in quality.jumps(raw)] == ["split"]


def test_missing_days_count_only_when_the_market_was_open():
    rows = _rows([100 + n for n in range(100)])
    days = [r.day for r in rows]
    few = quality.judge(rows[:10] + rows[12:], days)
    many = quality.judge(rows[:10] + rows[20:], days)
    assert (len(few.missing), few.verdict) == (2, "look")
    assert (len(many.missing), many.verdict, many.coverage) == (10, "do not use", 0.9)
    assert quality.judge(rows[:10] + rows[12:], days[:10] + days[12:]).verdict == "good"


def test_the_same_row_for_days_is_seen():
    rows = _rows([100, 101, 102, 103, 104])
    still = [r.model_copy(update={"day": d.day}) for r, d in zip([rows[0]] * 4, rows, strict=False)]
    assert _kinds([*still, rows[4]]) == {"frozen"}


def test_prices_that_start_long_after_the_asked_day_are_not_good():
    days = weekdays(START, 100)
    late = _rows([100 + n for n in range(100)])[95:]
    judged = quality.judge(late, days, since=START)
    assert (judged.verdict, round(judged.coverage, 6)) == ("do not use", 0.05)
    assert "late" in {f.kind for f in judged.faults}
    assert quality.judge(late, days, since=late[0].day).verdict == "good"


def test_a_share_that_nobody_trades_is_not_good_but_an_index_without_volume_is():
    rows = _rows([100 + n for n in range(60)])
    one = [r.model_copy(update={"volume": 0}) if n == 7 else r for n, r in enumerate(rows)]
    none = [r.model_copy(update={"volume": 0}) for r in rows]
    days = [r.day for r in rows]
    assert quality.judge(one, days, share=True).verdict == "look"
    assert quality.judge(none, days, share=True).verdict == "do not use"
    assert quality.judge(none, days).verdict == "good"


def test_a_close_that_does_not_move_for_a_week_is_seen_for_a_share():
    rows = _rows([100, 101, 102, 102, 102, 102, 102, 103])
    days = [r.day for r in rows]
    assert {f.kind for f in quality.judge(rows, days, share=True).faults} == {"frozen"}
    assert quality.judge(rows, days).verdict == "good"


def test_two_sources_that_disagree_are_named_with_their_days():
    one, other = _rows([100, 100, 100]), _rows([100.2, 103, 100])
    found = quality.differences(one, other, 0.005)
    assert [(d.day, round(d.percent, 1)) for d in found] == [(one[1].day, 3.0)]


# The gate for tests over many shares


def _panel(days: int = 60, **more: dict):
    data = FakeData(today=date(2026, 12, 31))
    for n in range(4):
        data.share(f"S{n}", start=START, days=days, wiggle=1, seed=n)
    open_days = weekdays(START, days)
    roster = {open_days[0]: frozenset(f"S{n}" for n in range(4))}
    prices = {f"S{n}": data.bars(f"S{n}", START).rows for n in range(4)}
    return open_days, more.get("roster") or roster, prices | more.get("prices", {})


def _codes(found) -> set[str]:
    return {f.code for f in found.findings}


def test_a_whole_panel_passes():
    found = panel.check(*_panel())
    assert (found.status, found.findings) == ("PASS", [])
    assert set(found.coverage) == {(d, 4, 4) for d in weekdays(START, 60)}


def test_a_company_that_vanished_blocks_the_test():
    days, roster, prices = _panel()
    prices["S1"] = prices["S1"][:20]
    found = panel.check(days, roster, prices)
    assert found.status == "INSUFFICIENT_DATA" and {"stopped", "coverage_low"} <= _codes(found)
    del prices["S1"]
    assert "never_seen" in _codes(panel.check(days, roster, prices))


def test_a_member_that_left_needs_no_price_after_that():
    days, roster, prices = _panel()
    roster[days[20]] = roster[days[0]] - {"S1"}
    prices["S1"] = prices["S1"][:20]
    assert panel.check(days, roster, prices).status == "PASS"


def test_a_member_that_joined_later_needs_no_price_before_that():
    days, roster, prices = _panel()
    roster = {days[0]: roster[days[0]] - {"S1"}, days[20]: roster[days[0]]}
    prices["S1"] = prices["S1"][20:]
    assert panel.check(days, roster, prices).status == "PASS"
    prices["S1"] = prices["S1"][10:]
    assert "coverage_low" in _codes(panel.check(days, roster, prices))


def test_a_member_whose_splits_are_not_known_blocks_the_test():
    found = panel.check(*_panel(), ["S2"])
    assert found.status == "INSUFFICIENT_DATA" and _codes(found) == {"splits_unknown"}


def test_todays_list_used_for_two_years_is_refused():
    days, roster, prices = _panel(500)
    assert _codes(panel.check(days, roster, prices)) == {"list_never_changes"}
    roster[days[250]] = roster[days[0]] - {"S1"}
    assert panel.check(days, roster, prices).status == "PASS"


def test_a_missed_split_blocks_and_a_single_missing_price_does_not():
    days, roster, prices = _panel()
    halved = [r if n < 30 else r.model_copy(update={k: getattr(r, k) / 2 for k in
              ("open", "high", "low", "close")}) for n, r in enumerate(prices["S2"])]  # fmt: skip
    assert "split" in _codes(panel.check(days, roster, prices | {"S2": halved}))
    many = {f"M{n}": prices["S0"] for n in range(60)}
    roster = {days[0]: frozenset(many)}
    found = panel.check(days, roster, many | {"M0": [r for r in many["M0"] if r.day != days[9]]})
    assert (found.status, _codes(found)) == ("WARN", {"prices_missing"})
