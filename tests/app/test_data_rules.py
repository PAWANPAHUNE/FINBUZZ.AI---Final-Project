"""The rule book: a value for a day, with its source, and a gap where there is none."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from finbuzz.data import calendar, rulebook
from finbuzz.data.contracts import Bar, DataGap
from finbuzz.data.engine import Engine

from .data_help import market  # noqa: F401


@pytest.mark.parametrize(
    ("name", "on", "value"),
    [
        ("stt.delivery.buy", date(2025, 3, 1), 0.1),
        ("stt.option.sell", date(2024, 9, 30), 0.0625),
        ("stt.option.sell", date(2024, 10, 1), 0.1),
        ("stt.option.sell", date(2026, 4, 1), 0.15),
        ("stt.future.sell", date(2026, 3, 31), 0.02),
        ("tax.equity.short_term", date(2024, 7, 22), 15),
        ("tax.equity.short_term", date(2024, 7, 23), 20),
        ("rates.repo", date(2026, 12, 3), 5.5),
        ("rates.repo", date(2026, 12, 4), 6.0),
        ("rates.repo", date(2022, 5, 3), 4.0),
        ("rates.repo", date(2024, 1, 1), 6.5),
        ("rates.crr", date(2025, 10, 31), 3.5),
        ("ppf.interest", date(2026, 12, 24), 7.1),
        ("ssy.interest", date(2023, 12, 31), 8.0),
        ("ssy.interest", date(2024, 1, 1), 8.2),
        ("scss.interest", date(2026, 12, 24), 8.2),
        ("nsc.interest", date(2026, 12, 24), 7.7),
        ("post_office.time_deposit.1_year.interest", date(2023, 6, 30), 6.8),
        ("tax.new_regime.rebate_up_to", date(2025, 3, 31), 700000),
    ],
)
def test_the_value_of_the_day_is_given(name: str, on: date, value: float) -> None:
    rule = rulebook.value(name, on)
    assert rule.value == value and rule.link.startswith("https://") and rule.verified


@pytest.mark.parametrize(
    "question",
    ["interest rate of a savings account", "EPS pension interest", "fixed deposit interest",
     "recurring deposit interest", "STT on lottery tickets", "repo rate of Japan", "tax",
     "stamp duty on a house"],
)  # fmt: skip
def test_a_word_no_rule_knows_is_not_passed_over(question: str) -> None:
    assert rulebook.search(question) == []


@pytest.mark.parametrize(
    ("question", "first"),
    [
        ("STT on delivery", "stt.delivery.buy"), ("what is the repo rate", "rates.repo"),
        ("lot size of Nifty 50", "lot.nifty50"), ("interest on gold bonds", "sgb.interest"),
        ("What was the STT on selling an option on 1 April 2026?", "stt.option.sell"),
        ("dividend TDS", "tax.dividend_deducted"), ("market holidays", "calendar.in.holidays"),
        ("long term capital gains tax on shares", "tax.equity.long_term"),
        ("income tax slabs in the new regime", "tax.new_regime.slabs"),
        ("PPF interest rate", "ppf.interest"), ("EPF interest rate", "epf.interest"),
        ("NSC interest rate", "nsc.interest"), ("NPS interest", "nps.interest"),
        ("What does Sukanya Samriddhi pay?", "ssy.interest"),
        ("senior citizens savings scheme rate", "scss.interest"),
        ("post office recurring deposit rate", "post_office.recurring_deposit.interest"),
        ("PPF limit a year", "ppf.most_a_year"),
        ("dividend tds threshold", "tax.dividend_deducted_above"),
    ],
)  # fmt: skip
def test_the_rule_that_was_asked_for_is_first(question: str, first: str) -> None:
    assert rulebook.search(question)[0] == first


def test_a_day_without_a_rule_is_a_gap() -> None:
    with pytest.raises(DataGap, match="starts on 01 Oct 2024"):
        rulebook.value("exchange_charge.nse.future", date(2020, 1, 1))
    with pytest.raises(DataGap, match="no rule called"):
        rulebook.value("stt.lottery")


def test_both_provident_funds_are_named_when_the_question_leaves_it_open() -> None:
    assert rulebook.search("provident fund interest") == ["epf.interest", "ppf.interest"]


def test_a_rate_that_is_not_declared_yet_is_a_gap_that_names_the_last_one() -> None:
    with pytest.raises(DataGap, match="until 31 Mar 2026 it was 8.25"):
        rulebook.value("epf.interest", date(2026, 12, 24))
    with pytest.raises(DataGap, match="until 31 Dec 2026 it was 7.1"):
        rulebook.value("ppf.interest", date(2027, 1, 1))
    with pytest.raises(DataGap):
        rulebook.value("nsc.interest", date(2022, 11, 1))


@pytest.mark.parametrize(
    ("on", "percent", "free"),
    [(date(2020, 5, 13), 10, 5000), (date(2020, 5, 14), 7.5, 5000),
     (date(2021, 3, 31), 7.5, 5000), (date(2021, 4, 1), 10, 5000),
     (date(2025, 4, 1), 10, 10000)],
)  # fmt: skip
def test_what_a_company_keeps_back_from_a_dividend(on, percent, free) -> None:
    taken, above = (rulebook.value(f"tax.dividend_deducted{x}", on) for x in ("", "_above"))
    assert (taken.value, above.value) == (percent, free)
    assert not taken.verified and rulebook.UNCHECKED in taken.note


def test_the_tax_of_2024_25_on_a_known_income() -> None:
    """140,000 on 15 lakh, as the page of the tax department has it."""
    due, below = 0.0, 0
    for up_to, percent in rulebook.value("tax.new_regime.slabs", date(2024, 12, 1)).value:
        top = min(1_500_000, up_to or 1_500_000)
        due += (top - below) * percent / 100
        below = top
    assert due == 140_000


def test_two_rules_for_one_day_are_refused(tmp_path) -> None:
    entry = (
        "- {name: a.b, value: 1, unit: x, from: 2020-01-01, to: null, source: 'https://a.example',"
        " verified: false, checked: 2026-01-01}\n"
    )
    (tmp_path / "a.yaml").write_text(entry + entry.replace("2020", "2021"))
    with pytest.raises(ValueError, match="same day"):
        rulebook.load(tmp_path)


def test_everything_the_charge_calculator_needs_is_there() -> None:
    names = [
        f"{kind}.{segment}{side}"
        for segment in ("delivery", "intraday", "future", "option")
        for kind, side in (("stt", ".buy"), ("stt", ".sell"), ("stamp_duty", ".buy"),
                           ("exchange_charge.nse", ""))
    ]  # fmt: skip
    for name in [*names, "sebi.turnover_fee", "gst.broker_services", "us.sec_fee.sell"]:
        assert isinstance(rulebook.value(name).value, (int, float)), name


def test_holidays_are_weekdays_so_the_list_was_typed_right() -> None:
    for name in ("calendar.in.holidays", "calendar.us.holidays"):
        for rule in rulebook.history(name):
            days = [date.fromisoformat(d) for d in rule.value]
            assert all(d.weekday() < 5 and rule.start <= d <= rule.end for d in days)


def test_days_with_trading_are_no_holidays() -> None:
    for rule in rulebook.history("calendar.in.extra_days"):
        for day in map(date.fromisoformat, rule.value):
            # On a weekday it is the hour of Diwali, on a day the list of holidays has too.
            listed = str(day) in rulebook.value("calendar.in.holidays", day).value
            assert day.weekday() > 4 or listed
    open_there = {d for r in rulebook.history("calendar.in.extra_days") for d in r.value}
    assert {"2024-01-20", "2025-02-01", "2026-02-01"} <= open_there
    assert "2024-11-01" not in rulebook.value("calendar.in.holidays", date(2024, 6, 1)).value


def test_the_repo_rate_is_a_series_of_changes_that_hides_the_future(market, db) -> None:
    engine = Engine(db, wait=1)
    known = engine.series("in.repo_rate", known_on=date(2026, 11, 1))
    assert (known[-1].period_end, known[-1].value) == (date(2026, 10, 7), 5.5)


def test_future_trading_days_come_from_the_list_or_are_a_gap(market, db) -> None:
    engine = Engine(db, wait=1)
    days = engine.trading_days(date(2027, 1, 25), date(2027, 1, 29))
    assert days == [date(2027, 1, d) for d in (25, 27, 28, 29)]
    with pytest.raises(DataGap, match="holidays"):
        engine.trading_days(date(2029, 1, 1), date(2029, 1, 31))


GOOD_FRIDAY = date(2020, 4, 10)


def test_a_later_price_proves_that_the_last_day_asked_for_was_a_holiday(market, db) -> None:
    """A year without a list, and a period that ends on that long weekend."""

    def of(last: date):
        def many_bars(symbols, start, end, *, market):
            days = [date(2020, 4, 1) + timedelta(n) for n in range(40)]
            rows = [
                Bar(day=d, open=1, high=1, low=1, close=1, volume=1)
                for d in days
                if start <= d <= min(end, last) and d.weekday() < 5 and d != GOOD_FRIDAY
            ]
            return {symbols[0]: SimpleNamespace(rows=tuple(rows))}, {}

        return many_bars

    asked = db, of(date(2020, 5, 8)), date(2020, 4, 7), date(2020, 4, 12), "IN"
    assert calendar.trading_days(*asked) == [date(2020, 4, d) for d in (7, 8, 9)]
    # With no price after it nobody can say whether that Friday was a holiday.
    with pytest.raises(DataGap, match="10 Apr 2020"):
        calendar.trading_days(db, of(date(2020, 4, 9)), *asked[2:])
