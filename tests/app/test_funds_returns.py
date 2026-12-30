"""What a fund gave, and what a commission cost, by hand."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date as D

import pytest

from finbuzz.services.funds import mine, plans, returns

from .fake_data import FakeData, weekdays
from .service_help import run_capability

TODAY = D(2026, 12, 24)
DIRECT, REGULAR = "122639", "122640"


@pytest.fixture(autouse=True)
def today(monkeypatch):
    for module in (returns, plans, mine):
        monkeypatch.setattr(module, "local_day", lambda market: TODAY)


def made(number, values, start, name, data=None):
    fake = data or FakeData(today=TODAY)
    fake.fund(number, values, start)
    fake.share(number, kind="fund", name=name, closes=[1.0], start=start)
    return fake


def ask(db, founder, name, data, **given):
    run = run_capability(db, founder, f"funds.{name}", given, data=data)
    assert run["result"]["payload"], run["reason"]
    return run["result"]


def refused(db, founder, name, data, **given):
    run = run_capability(db, founder, f"funds.{name}", given, data=data)
    assert run["result"]["payload"] is None
    return run["result"]["reason_code"], run["reason"]


def fact(result, label):
    return next(f["value"] for f in result["payload"]["facts"] if f["label"] == label)


def table(result, title):
    return next(t["rows"] for t in result["payload"]["tables"] if t["title"] == title)


def notes(result):
    return " ".join(result["payload"]["notes"])


def growing(rate, start, end, first=100.0):
    """A value that grows by one steady rate a year, on every weekday."""
    days = [d for d in weekdays(start, 3000) if d <= end]
    return [first * (1 + rate) ** ((d - start).days / 365) for d in days]


def test_a_steady_fund_gives_its_rate_in_every_period(db, founder):
    start = D(2020, 1, 1)
    fake = made(DIRECT, growing(0.12, start, TODAY), start, "Alpha Fund - Direct Plan - Growth")
    result = ask(db, founder, "returns", fake, fund=DIRECT, start=start, monthly=1000)
    assert fact(result, "Return a year") == pytest.approx(12, abs=0.05)
    assert fact(result, "Deepest fall") == 0
    assert fact(result, "Return a year, paid monthly") == pytest.approx(12, abs=0.05)
    rows = table(result, "Every holding period")
    assert [r[0] for r in rows] == ["one year", "3 years", "5 years"]
    for row in rows:
        assert row[2:5] == pytest.approx([12, 12, 12], abs=0.1)
        assert row[5] == 0
    # It only rises, so all at once wins every time.
    assert all(r[2] == 100 for r in table(result, "The same money, all at once or monthly"))
    # 84 payments: 1 Jan 2020 to 1 Dec 2026.
    assert fact(result, "Paid in monthly") == 84000
    assert "not called direct" not in notes(result)


def test_a_fund_that_changed_its_kind_counts_only_after_the_change(db, founder):
    """Three years at 20% as one fund, then three years without any growth as another."""
    start, changed = D(2020, 1, 1), D(2023, 1, 2)
    before = growing(0.20, start, D(2022, 12, 30))
    after = [before[-1]] * len([d for d in weekdays(changed, 2000) if d <= TODAY])
    fake = made(DIRECT, before + after, start, "Alpha Fund - Direct Plan - Growth")
    whole = ask(db, founder, "returns", fake, fund=DIRECT, start=start)
    assert fact(whole, "Return a year") > 8
    assert "enter the day" in notes(whole)
    parted = ask(db, founder, "returns", fake, fund=DIRECT, start=start, changed_on=changed)
    assert fact(parted, "Return a year") == 0
    old = table(parted, "Before the change, not counted above")[0]
    assert old[:2] == ["2020-01-01", "2022-12-30"] and old[2] == pytest.approx(20, abs=0.05)


def test_values_from_before_the_new_kinds_are_named(db, founder):
    start = D(2017, 1, 2)
    fake = made(DIRECT, growing(0.1, start, TODAY), start, "Alpha Fund - Direct Plan - Growth")
    old = ask(db, founder, "returns", fake, fund=DIRECT, start=start)
    assert "06 Oct 2017" in notes(old)
    new = ask(db, founder, "returns", fake, fund=DIRECT, start=D(2020, 1, 1))
    assert "06 Oct 2017" not in notes(new)


def test_a_plan_that_pays_out_is_refused(db, founder):
    start = D(2020, 1, 1)
    fake = made(DIRECT, growing(0.1, start, TODAY), start, "Alpha Fund - Direct Plan - IDCW")
    code, why = refused(db, founder, "returns", fake, fund=DIRECT)
    assert code == "payout_plan" and "growth option" in why


def test_a_unit_that_was_split_is_refused(db, founder):
    start = D(2020, 1, 1)
    line = growing(0.1, start, TODAY)
    line = line[:500] + [v / 10 for v in line[500:]]
    fake = made(DIRECT, line, start, "Alpha Fund - Direct Plan - Growth")
    assert refused(db, founder, "returns", fake, fund=DIRECT)[0] == "unit_changed"


def test_a_price_index_is_named_as_an_easy_yardstick(db, founder):
    start = D(2022, 1, 3)
    fake = made(DIRECT, growing(0.12, start, TODAY), start, "Alpha Fund - Direct Plan - Growth")
    fake.share("NIFTY50", kind="index", closes=growing(0.10, start, TODAY), start=start)
    fake.share("INFY", closes=growing(0.10, start, TODAY), start=start)
    result = ask(db, founder, "returns", fake, fund=DIRECT, start=start, compare_with="nifty50")
    assert "without dividends" in notes(result)
    assert table(result, "Every holding period")[0][6] == 100
    assert "is no index" in refused(
        db, founder, "returns", fake, fund=DIRECT, start=start, compare_with="INFY"
    )[1]  # fmt: skip


def test_a_name_that_means_two_plans_is_asked_for(db, founder):
    start = D(2024, 1, 1)
    fake = made(DIRECT, growing(0.1, start, TODAY), start, "Alpha Fund - Direct Plan - Growth")
    made(REGULAR, growing(0.1, start, TODAY), start, "Alpha Fund - Regular Plan - Growth", fake)
    code, why = refused(db, founder, "returns", fake, fund="alpha fund")
    assert code == "which_fund" and DIRECT in why and REGULAR in why
    assert ask(db, founder, "returns", fake, fund="alpha fund - direct")


def test_a_fund_that_ended_is_not_shown_as_todays(db, founder):
    start = D(2020, 1, 1)
    fake = made(DIRECT, growing(0.1, start, D(2024, 3, 1)), start, "Alpha - Direct Plan - Growth")
    result = ask(db, founder, "returns", fake, fund=DIRECT, start=start)
    assert result["status"] == "stale" and "may have ended" in notes(result)


# Direct against regular


def two(direct=(100, 110, 121), regular=(100, 109, 118.81)):
    """Three days a year apart: 10% a year against 9% a year."""
    days = [D(2023, 12, 22), D(2024, 12, 20), D(2025, 12, 22)]
    fake = FakeData(today=TODAY)
    for number, values, name in ((DIRECT, direct, "Direct"), (REGULAR, regular, "Regular")):
        fake.fund(number, [1.0], days[0])
        bar = fake._navs[number][0]
        fake._navs[number] = [
            bar.model_copy(update={"day": d, "open": v, "high": v, "low": v, "close": v})
            for d, v in zip(days, values, strict=True)
        ]
        fake.share(number, kind="fund", name=f"Alpha Fund - {name} Plan - Growth", closes=[1.0])
    return fake


def test_the_cost_of_a_commission_by_hand(db, founder):
    """1,00,000 on the first day and 50,000 on the second.
    Direct: 1000 + 454.5454 units x 121 = 176,000. Regular: 1000 + 458.7156 x 118.81 = 173,310."""
    result = ask(db, founder, "plans", two(), commission_plan=REGULAR, direct_plan=DIRECT,
                 payments="2023-12-22, 1,00,000\n2024-12-20, 50000", years_more=10)  # fmt: skip
    assert fact(result, "Worth in the direct plan") == 176000
    assert fact(result, "Worth in your plan") == 173310
    assert fact(result, "Cost of the commission so far") == 2690
    assert fact(result, "Paid in") == 150000
    # Both rates count the same days, so the gap is (121 / 118.81) ** (1 / years) - 1.
    years = (D(2025, 12, 22) - D(2023, 12, 22)).days / 365.25
    gap = (121 / 118.81) ** (1 / years) - 1
    assert fact(result, "Gap a year") == pytest.approx(gap * 100, abs=0.01)
    later = table(result, "If the gap stays and you put in nothing more")[0]
    assert later[1] == pytest.approx((1 - 1 / (1 + gap) ** 10) * 100, abs=0.02)


def test_two_funds_and_mixed_up_plans_are_refused(db, founder):
    fake = two()
    once = {"since": "2023-12-22", "once": 1000}
    swapped = refused(db, founder, "plans", fake, commission_plan=DIRECT, direct_plan=REGULAR,
                      **once)  # fmt: skip
    assert swapped[0] == "not_direct"
    made("999999", [100, 101], D(2023, 12, 22), "Beta Fund - Direct Plan - Growth", fake)
    assert refused(db, founder, "plans", fake, commission_plan=REGULAR, direct_plan="999999",
                   **once)[0] == "two_funds"  # fmt: skip


def test_payments_before_the_direct_plan_existed_are_refused(db, founder):
    fake = two()
    fake._navs[DIRECT] = fake._navs[DIRECT][1:]
    code, why = refused(db, founder, "plans", fake, commission_plan=REGULAR, direct_plan=DIRECT,
                        since="2023-12-22", once=1000)  # fmt: skip
    assert code == "no_direct_value" and "20 Dec 2024" in why


def test_payments_before_both_plans_existed_are_refused(db, founder):
    code, why = refused(db, founder, "plans", two(), commission_plan=REGULAR, direct_plan=DIRECT,
                        since="2010-01-01", monthly=1000)  # fmt: skip
    assert code == "no_value" and "before 22 Dec 2023" in why


def test_a_year_over_a_leap_day_without_a_full_period_is_refused_in_words(db, founder):
    start = D(2024, 1, 15)
    fake = made(DIRECT, growing(0.1, start, D(2025, 1, 14)), start, "Alpha - Direct Plan - Growth")
    code, _ = refused(db, founder, "returns", fake, fund=DIRECT, start=start, end="2025-01-14")
    assert code == "too_short"


def test_payments_need_one_way_to_be_entered(db, founder):
    for given in ({}, {"since": "2023-12-22"}, {"once": 1000},
                  {"since": "2023-12-22", "once": 5, "payments": "2023-12-22, 5"}):  # fmt: skip
        why = refused(db, founder, "plans", two(), commission_plan=REGULAR, direct_plan=DIRECT,
                      **given)[1]  # fmt: skip
        assert "enter your payments" in why


# What you hold


def test_your_funds_by_hand(db, founder):
    """100 units at 50 that cost 40, 10 units at 30 with no cost known, and a share."""
    near = D(2026, 12, 21)
    fake = made(DIRECT, [49, 50], near, "Alpha Fund - Direct Plan - Growth")
    made(REGULAR, [29, 30], near, "Alpha Fund - Regular Plan - Growth", fake)
    held = f"{DIRECT}, 100, 40\n{REGULAR}, 10\nINFY, 5, 1400\n555555, 3"
    result = ask(db, founder, "mine", fake, holdings=held)
    assert fact(result, "Worth in all") == 5300
    assert fact(result, "In commission plans") == 300
    assert fact(result, "Gain") is None
    assert [r[5] for r in table(result, "One by one")] == [1000, None]
    assert table(result, "Held twice")[0][1] == f"{DIRECT}, {REGULAR}"
    assert table(result, "Not counted")[0][0] == "555555"
    assert result["status"] == "partial"
    assert "1 holdings are no funds" in notes(result)


def test_an_etf_has_no_commission_plan(db, founder):
    """100 units at 50 of an ETF, and 10 at 30 of a fund that holds ETFs: only the second counts."""
    near = D(2026, 12, 21)
    fake = made(DIRECT, [49, 50], near, "Nippon India ETF Nifty 50 BeES")
    made(REGULAR, [29, 30], near, "Alpha Gold ETF Fund of Fund - Growth", fake)
    result = ask(db, founder, "mine", fake, holdings=f"{DIRECT}, 100, 40\n{REGULAR}, 10, 20")
    assert fact(result, "In commission plans") == 300
    assert [r[6] for r in table(result, "One by one")] == ["ETF", "commission"]


def test_no_fund_among_the_holdings_is_said(db, founder):
    assert refused(db, founder, "mine", FakeData(today=TODAY), holdings="INFY, 5, 1400")[0] == (
        "no_fund"
    )
