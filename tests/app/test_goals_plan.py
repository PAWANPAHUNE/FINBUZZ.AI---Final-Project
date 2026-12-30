"""Goals, retirement, schemes, net worth and the health check, by hand."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date as D

import numpy as np
import pytest

from finbuzz.finance import goals
from finbuzz.services.goals import common, schemes, worth

from .fake_data import FakeData
from .service_help import run_capability

TODAY = D(2026, 12, 24)


@pytest.fixture(autouse=True)
def today(monkeypatch):
    for module in (common, schemes, worth):
        monkeypatch.setattr(module, "local_day", lambda market: TODAY)


def ask(db, founder, name, data=None, **given):
    run = run_capability(db, founder, f"goals.{name}", given, data=data or FakeData(today=TODAY))
    assert run["result"]["payload"], run["reason"]
    return run["result"]


def refused(db, founder, name, data=None, **given):
    run = run_capability(db, founder, f"goals.{name}", given, data=data or FakeData(today=TODAY))
    assert run["result"]["payload"] is None
    return run["result"]["reason_code"], run["reason"]


def fact(result, label):
    return next(f["value"] for f in result["payload"]["facts"] if f["label"] == label)


def table(result, title):
    return next(t["rows"] for t in result["payload"]["tables"] if t["title"] == title)


def notes(result):
    return " ".join(result["payload"]["notes"])


STILL = {"grows": 0, "swings": 0, "prices_rise": 0}


def test_a_goal_without_growth_by_hand(db, founder):
    """12,00,000 in five years with 3,00,000 saved: 9,00,000 / 60 = 15,000 a month."""
    result = ask(db, founder, "plan", goals="House, 1200000, 5, 300000", can_pay=15000, **STILL)
    assert fact(result, "Needed each month for all goals") == 15000
    assert result["status"] == "ok"
    assert "You can put in ₹15,000" in result["payload"]["headline"]


def test_growth_and_prices_by_hand(db, founder):
    """1,00,000 in one year, prices +10%, growth 12%: 1,10,000 = m x sum of 1.12^(k/12), k 1..12."""
    result = ask(db, founder, "plan", goals="Trip, 100000, 1", grows=12, swings=0, prices_rise=10)
    unit = sum(1.12 ** (k / 12) for k in range(1, 13))
    assert fact(result, "Needed each month for all goals") == round(110000 / unit) == 8616
    assert table(result, "Your goals")[0][2] == 110000


def test_a_goal_that_cannot_be_reached_says_so_and_what_would_do(db, founder):
    """12,00,000 in one year with 10,000 a month: 1,00,000 a month is needed, or ten years, or a
    goal of 1,20,000."""
    result = ask(db, founder, "plan", goals="House, 1200000, 1", can_pay=10000, **STILL)
    said = result["payload"]["headline"]
    assert "cannot be reached" in said and "none of 4000 futures" in said
    assert (result["status"], result["reason_code"]) == ("partial", "goal_not_reached")
    assert table(result, "What would do instead") == [["House", 100000, 10, 120000]]
    row = table(result, "Your money, in the order of your goals")[0]
    assert row[1:] == [10000, 10000, 0, "not enough"]


def test_a_goal_that_runs_away_is_never_reached(db, founder):
    """Prices rise by 12% a year and the money does not grow: waiting never helps."""
    result = ask(db, founder, "plan", goals="House, 1200000, 5", can_pay=2000, grows=0, swings=0,
                 prices_rise=12)  # fmt: skip
    assert table(result, "What would do instead")[0][2] == "never within 45 years"


def test_a_swing_asks_for_more_and_is_never_certain(db, founder):
    still = ask(db, founder, "plan", goals="House, 1200000, 8", grows=10, swings=0)
    wild = ask(db, founder, "plan", goals="House, 1200000, 8", grows=10, swings=18)
    label = "Needed each month for all goals"
    assert fact(wild, label) > fact(still, label) * 1.2
    assert "no forecast" in notes(wild)
    assert not any(w in wild["payload"]["headline"].lower() for w in ("will have", "guarant"))


def test_the_first_goals_get_the_money_first(db, founder):
    result = ask(db, founder, "plan", goals="A, 120000, 1\nB, 120000, 1", can_pay=15000, **STILL)
    rows = table(result, "Your money, in the order of your goals")
    assert [r[1] for r in rows] == [10000, 5000]
    assert [r[4] for r in rows] == ["enough", "not enough"]
    assert "reaches 1 of your 2 goals" in result["payload"]["headline"]


TWO = "A, 120000, 1\nB, 240000, 2"


def test_the_payment_of_a_finished_goal_goes_into_the_next(db, founder):
    """A takes 10,000 for a year. B: (P - 10,000) x 12 + P x 12 = 2,40,000, so P = 15,000 and not
    the 20,000 of both alone."""
    result = ask(db, founder, "plan", goals=TWO, can_pay=15000, **STILL)
    assert fact(result, "Needed each month for all goals") == 15000
    assert [r[3] for r in table(result, "Your goals")] == [10000, 10000]
    rows = table(result, "Your money, in the order of your goals")
    assert rows == [["A", 10000, 10000, 100, "enough"], ["B", 5000, 15000, 100, "enough"]]
    assert result["status"] == "ok"


def test_too_little_for_the_second_goal_counts_what_the_first_sets_free(db, founder):
    """14,000: B gets 4,000 x 12 + 14,000 x 12 = 2,16,000, and 3,84,000 after a third year."""
    result = ask(db, founder, "plan", goals=TWO, can_pay=14000, **STILL)
    rows = table(result, "Your money, in the order of your goals")
    assert rows[1] == ["B", 4000, 14000, 0, "not enough"]
    assert table(result, "What would do instead") == [["B", 15000, 3, 216000]]
    assert result["reason_code"] == "goal_not_reached"


def test_the_chance_of_all_goals_is_that_of_the_sum_one_entered(db, founder):
    """It is never above the chance of the least likely goal. The page used to show the chance with
    the sum that would be needed: 69 of 100, beside a goal that 3 of 100 futures reached."""
    goals_ = "House, 2500000, 10\nEducation, 2000000, 14, 0, 9"
    label = "Reached with what you put in"
    seen = []
    for pay in (25000, 40000, 60000):
        result = ask(db, founder, "plan", goals=goals_, can_pay=pay)
        each = [r[3] for r in table(result, "Your money, in the order of your goals")]
        assert fact(result, label) <= min(each)
        seen.append(fact(result, label))
        held = next(f for f in result["payload"]["facts"] if f["label"] == label)
        assert held["unit"] == "of 100 futures"
    assert seen == sorted(seen) and seen[0] < 10 < seen[-1]
    # The other one stays, and says that it belongs to another sum.
    with_that = next(f for f in result["payload"]["facts"] if f["label"].startswith("All goals"))
    assert with_that["how"] == "with that sum"


def test_one_goal_has_its_chance_too_and_without_a_sum_there_is_none(db, founder):
    one = ask(db, founder, "plan", goals="House, 2500000, 10", can_pay=25000)
    row = table(one, "Your money, in the order of your goals")[0]
    assert fact(one, "Reached with what you put in") == row[3]
    none = ask(db, founder, "plan", goals="House, 2500000, 10")
    assert not any(f["label"] == "Reached with what you put in" for f in none["payload"]["facts"])


def _own_calculation(pay: float) -> tuple[float, float]:
    """By hand, with none of Finbuzz's code: one pot, the house paid first. In how many of 100
    futures each goal is reached, and in how many both."""
    rng = np.random.default_rng(7)
    months = 14 * 12
    growth = np.log1p(0.09) / 12 + 0.12 / 12**0.5 * rng.standard_normal((20_000, months))
    pot, both = np.full(20_000, 400_000.0), np.ones(20_000, bool)
    goals_ = {72: 2_500_000 * 1.06**6, 168: 2_000_000 * 1.09**14}
    for m in range(months):
        pot = (pot + pay * 1.05 ** (m // 12)) * np.exp(growth[:, m])
        if cost := goals_.get(m + 1):
            met = pot >= cost
            pot, both = pot - np.where(met, cost, 0), both & met
    return 100 * both.mean()


HOUSE_AND_SCHOOL = "House deposit, 2500000, 6, 400000\nEducation, 2000000, 14, 0, 9"


def test_money_above_what_is_needed_is_invested_too(db, founder):
    seen = {}
    for pay in (34675, 40000):
        result = ask(db, founder, "plan", goals=HOUSE_AND_SCHOOL, can_pay=pay, step_up=5)
        seen[pay] = fact(result, "Reached with what you put in")
        assert seen[pay] == pytest.approx(_own_calculation(pay), abs=2)
    assert seen[40000] > seen[34675] + 10


def test_enough_is_said_to_be_for_each_goal_and_not_for_both(db, founder):
    result = ask(db, founder, "plan", goals=HOUSE_AND_SCHOOL, can_pay=40000, step_up=5)
    needed = fact(result, "Needed each month for all goals")
    again = ask(db, founder, "plan", goals=HOUSE_AND_SCHOOL, can_pay=needed, step_up=5)
    assert min(r[3] for r in table(again, "Your money, in the order of your goals")) == 80
    assert fact(again, "Reached with what you put in") < 80
    assert (
        "for each goal in 80 of 100 futures, and for all of them at once in"
        in (again["payload"]["headline"])
    )


def test_the_futures_drawn_are_those_in_which_the_goal_is_counted(db, founder):
    """With ₹40,000 the house is reached in more than 90 of 100: the tenth that ends lowest still
    has what it costs. What is needed each month is the sum that is said, with its yearly raise."""
    result = ask(db, founder, "plan", goals=HOUSE_AND_SCHOOL, can_pay=40000, step_up=5)
    house = table(result, "Your money, in the order of your goals")[0]
    worst = table(result, "The first goal, with what it gets of your money")[0][1]
    assert house[3] > 90 and worst >= table(result, "Your goals")[0][2]
    by_year = result["payload"]["charts"][0]["series"]["Needed"]
    needed = fact(result, "Needed each month for all goals")
    assert by_year[0] == needed and by_year[1] == pytest.approx(needed * 1.05, abs=1)
    assert result["payload"]["data"]["sure"] == 80


def test_the_range_of_the_first_goal_is_that_of_the_money_it_gets(db, founder):
    """12,00,000 in five years, 10,000 a month and no growth: 6,00,000 in every future."""
    result = ask(db, founder, "plan", goals="House, 1200000, 5", can_pay=10000, **STILL)
    title = "The first goal, with what it gets of your money"
    assert table(result, title)[:3] == [
        ["One of ten ended below", 600000],
        ["Half ended below", 600000],
        ["One of ten ended above", 600000],
    ]


def test_the_sum_for_all_does_not_depend_on_the_order_of_the_goals(db, founder):
    other = "B, 240000, 2\nA, 120000, 1"
    enough = ask(db, founder, "plan", goals=other, can_pay=15000, **STILL)
    assert fact(enough, "Needed each month for all goals") == 15000
    assert enough["status"] == "ok"
    assert all(r[4] == "enough" for r in table(enough, "Your money, in the order of your goals"))
    # With too little the most important goal comes first: B takes 10,000 of 12,000 for two years.
    short = ask(db, founder, "plan", goals=other, can_pay=12000, **STILL)
    rows = table(short, "Your money, in the order of your goals")
    assert [r[:2] for r in rows] == [["B", 10000], ["A", 2000]]
    assert [r[4] for r in rows] == ["enough", "not enough"]


def _one_pot(pay, wants, saved, step_up=0.0):
    """Month by month in the same futures: all is invested, each goal is taken out when it is due,
    the first one first. `wants` are (month, cost). Which futures reach each goal."""
    paths = goals.growth([(540, 0.09, 0.12)])
    pot, met = np.full(len(paths), float(saved)), {}
    for m in range(max(month for month, _ in wants)):
        pot = (pot + pay * (1 + step_up) ** (m // 12)) * paths[:, m]
        for n, (month, cost) in enumerate(wants):
            if month == m + 1:
                met[n] = pot >= cost - 20
                pot = pot - np.where(met[n], cost, 0)
    return [met[n] for n in range(len(wants))]


def test_a_raise_and_a_swing_with_two_goals_agree_with_the_futures(db, founder):
    """The sum that is said to be enough is tried in the same futures, month by month."""
    result = ask(db, founder, "plan", goals="A, 300000, 2\nB, 900000, 6, 100000", grows=9,
                 swings=12, prices_rise=6, step_up=5)  # fmt: skip
    whole = fact(result, "Needed each month for all goals")
    alone = [r[3] for r in table(result, "Your goals")]
    assert max(alone) <= whole < sum(alone)
    wants = [(24, 300000 * 1.06**2), (72, 900000 * 1.06**6)]
    reached = [met.mean() for met in _one_pot(whole, wants, 100000, 0.05)]
    assert min(reached) == pytest.approx(0.8, abs=0.002)


def test_all_goals_at_once_is_counted_in_the_same_futures(db, founder):
    """The chance is counted again here from the same futures."""
    result = ask(db, founder, "plan", goals="A, 300000, 2\nB, 900000, 6", grows=9, swings=12,
                 prices_rise=6)  # fmt: skip
    whole = fact(result, "Needed each month for all goals")
    first, second = _one_pot(whole, [(24, 300000 * 1.06**2), (72, 900000 * 1.06**6)], 0)
    said = fact(result, "All goals met in one and the same future")
    assert abs(said - (first & second).mean() * 100) <= 1 and said <= 80
    assert f"for all of them at once in {said}" in result["payload"]["headline"]


def test_the_sum_that_is_advised_passes_its_own_check(db, founder):
    """Three goals, the most important ones not the nearest. Whoever pays what is asked for a goal
    and all above it must see it as enough."""
    asked = "Education, 2000000, 14\nHouse, 2500000, 6\nCar, 1500000, 10"
    short = ask(db, founder, "plan", goals=asked, can_pay=20000)
    advised = {r[0]: r[1] for r in table(short, "What would do instead")}
    for n, name in ((1, "House"), (2, "Car")):
        again = ask(db, founder, "plan", goals=asked, can_pay=advised[name])
        rows = table(again, "Your money, in the order of your goals")
        assert [r[4] for r in rows[: n + 1]] == ["enough"] * (n + 1)


def test_a_swing_can_be_measured_on_an_index(db, founder):
    fake = FakeData(today=TODAY)
    fake.share("NIFTY50", kind="index", start=D(2018, 1, 1), days=2300, price=100, trend=0.04,
               wiggle=1)  # fmt: skip
    result = ask(db, founder, "plan", fake, goals="House, 1200000, 8", like="nifty50")
    # One percent a day is about 16% a year.
    assert 12 < fact(result, "Swing a year assumed") < 21
    assert "was measured on" in notes(result)


# After work


LIFE = {"age": 40, "stop_at": 50, "live_to": 60, "spending": 10000, "grows_after": 0,
        "swings_after": 0, **STILL}  # fmt: skip


def test_retirement_without_growth_by_hand(db, founder):
    """Ten years of 10,000 a month are 12,00,000. 2,40,000 are saved: 9,60,000 / 120 = 8,000."""
    result = ask(db, founder, "retire", saved=240000, can_pay=8000, **LIFE)
    assert fact(result, "Needed each month until you stop") == 8000
    assert fact(result, "In hand on the first day without work") == 1200000
    assert fact(result, "Lasts in") == 100
    assert result["status"] == "ok"


def test_paying_what_is_said_to_be_needed_is_enough(db, founder):
    """The needed sum is shown in whole rupees. Who pays just that must not hear "not enough"."""
    life = {"age": 35, "stop_at": 60, "live_to": 90, "spending": 60000, "saved": 2000000}
    needed = fact(ask(db, founder, "retire", **life), "Needed each month until you stop")
    result = ask(db, founder, "retire", can_pay=needed, **life)
    assert (fact(result, "Lasts in"), result["status"], result["reason_code"]) == (80, "ok", "")
    assert result["payload"]["headline"].startswith("Stopping at 60 works in 80 of 100 futures")
    rows = {r[0]: r[2] for r in table(result, "If you stopped at another age, paying the same")}
    assert (rows[59], rows[60]) == ("no", "yes")


def test_a_house_on_the_way_is_paid_first(db, founder):
    """3,60,000 at 42 with nothing saved: 15,000 a month until then, whatever comes later."""
    result = ask(db, founder, "retire", saved=0, can_pay=13000, needs="House, 360000, 42", **LIFE)
    assert fact(result, "Needed each month until you stop") == 15000
    assert fact(result, "Lasts in") == 0
    assert "in none of the futures" in result["payload"]["headline"]


def test_the_first_age_that_works(db, founder):
    """7,000 a month. Stopping at a: 7,000 x 12 x (a - 40) >= 1,20,000 x (60 - a): a >= 51.76."""
    result = ask(db, founder, "retire", saved=0, can_pay=7000, **LIFE)
    assert "The first age that works is 52" in result["payload"]["headline"]
    rows = {r[0]: r[2] for r in table(result, "If you stopped at another age, paying the same")}
    assert (rows[51], rows[52]) == ("no", "yes")
    # 8,40,000 pay for 84 months: until 57.
    assert table(result, "Until what age it lasts")[1][1] == 57


def test_ages_in_the_wrong_order_are_refused(db, founder):
    why = refused(db, founder, "retire", saved=0, **{**LIFE, "stop_at": 60, "live_to": 60})[1]
    assert "must rise" in why


# Schemes


def test_ppf_over_the_turn_of_the_year_by_hand(db, founder):
    """24 December: January to March and nine months gone make twelve on 1,00,000 = 7,100. Then
    1,50,000 in April for a year: (1,07,100 + 1,50,000) x 7.1% x 9 / 12 up to December."""
    result = ask(db, founder, "schemes", years=1, ppf_balance=100000, ppf_yearly=150000,
                 prices_rise=0)  # fmt: skip
    rows = table(result, "PPF by year")
    assert rows[0] == ["2027-03-31", 0, 7100, 107100]
    assert rows[1][2] == round(257100 * 0.071 * 9 / 12)
    assert fact(result, "All together at the end") == rows[1][3] == 257100 + 13691


def test_in_march_the_interest_of_the_whole_year_is_not_lost(db, founder, monkeypatch):
    """10,00,000 at 7.1%: 71,000 on 31 March 2027, then 7.1% of 10,71,000 = 76,041 a year on."""
    monkeypatch.setattr(schemes, "local_day", lambda market: D(2027, 3, 20))
    result = ask(db, founder, "schemes", years=1, ppf_balance=1000000, prices_rise=0,
                 epf_balance=2000000)  # fmt: skip
    assert table(result, "PPF by year") == [["2028-03-31", 0, 76041, 1147041]]
    # EPF: 20,00,000 x 1.0825 x 1.0825.
    assert table(result, "EPF by year")[0][3] == round(2000000 * 1.0825**2)
    assert "₹71,000 of it is added on 31 March" in notes(result)


def test_ppf_paid_monthly_begins_in_april_and_never_passes_the_limit(db, founder):
    """What you still put in before the end of March is all of this year: 50,000, not 87,500."""
    result = ask(db, founder, "schemes", years=2, ppf_balance=0, ppf_yearly=150000, ppf_now=50000,
                 ppf_monthly=True, prices_rise=0)  # fmt: skip
    assert [r[1] for r in table(result, "PPF by year")] == [50000, 150000, 112500]


def test_ppf_above_the_limit_is_refused(db, founder):
    assert refused(db, founder, "schemes", years=5, ppf_yearly=200000)[0] == "above_limit"


def test_epf_uses_the_ceiling_of_today(db, founder):
    result = ask(db, founder, "schemes", years=1, epf_balance=0, epf_pay=50000, epf_full_pay=True)
    said = notes(result)
    # 12% of 50,000; pension 8.33% of 25,000, the ceiling since September 2026.
    assert "₹6,000 from you" in said and "₹2,082.50 into the pension" in said
    assert "₹3,917.50 from the employer" in said
    assert "Not verified" in said


def test_nps_is_not_worked_out_without_your_own_growth(db, founder):
    code, why = refused(db, founder, "schemes", years=20, nps_balance=100000)
    assert code == "no_rate" and "no fixed rate" in why


def test_the_pension_from_nps_by_hand(db, founder):
    """1 crore stays 1 crore: 20% buys a pension; 20,00,000 x 6% / 12 = 10,000 a month."""
    result = ask(db, founder, "schemes", years=20, nps_balance=10000000, nps_grows=0, nps_swings=0,
                 nps_pension_rate=6)  # fmt: skip
    assert fact(result, "NPS that must buy a pension") == 2000000
    assert fact(result, "Pension a month from it") == 10000
    small = ask(db, founder, "schemes", years=20, nps_balance=700000, nps_grows=0, nps_swings=0)
    assert fact(small, "NPS that must buy a pension") == 0
    assert refused(db, founder, "schemes", years=20, nps_balance=10, nps_grows=0,
                   nps_pension_part=10)[0] == "below_limit"  # fmt: skip


# What you own, and the check


def test_net_worth_by_hand(db, founder):
    result = ask(db, founder, "net_worth", spending=50000,
                 own="Bank, cash, 1,50,000\nFund, fund, 850000\nFlat, property, 6000000",
                 owe="Home, 4000000, 9, 25000\nCard, 50000, 40, 5000")  # fmt: skip
    assert fact(result, "Net worth") == 2950000
    assert fact(result, "At hand within days") == 1000000
    assert fact(result, "Months of spending in cash and deposits") == 3
    assert fact(result, "Interest on the loans a year") == 380000
    assert table(result, "What you owe, the dearest first")[0][0] == "Card"
    # 40,00,000 x 9% / 12 = 30,000 a month of interest alone.
    assert "Home does not even cover its interest" in notes(result)


HOUSE = {
    "income": 100000, "spending": 50000, "at_hand": 150000, "loan_payments": 25000,
    "loans_left": 2000000, "relying": 2, "life_cover": 5000000, "health_cover": 0,
}  # fmt: skip


def test_the_health_check_by_hand(db, founder):
    """75,000 go out: 1,50,000 last two months. Cover: 50,000 x 12 x 10 + 20,00,000 - 1,50,000
    = 78,50,000, of which 50,00,000 is there."""
    result = ask(db, founder, "health", years_needed=10, **HOUSE)
    assert fact(result, "Months the money at hand lasts") == 2
    assert fact(result, "Missing for that") == 9 * 75000 - 150000
    assert fact(result, "Gap in life insurance") == 2850000
    assert fact(result, "Income that goes into loans") == 25
    assert fact(result, "Left each month") == 25000
    results = {r[0]: r[3] for r in table(result, "The check")}
    assert results["Loan payments"] == results["Left to save"] == "fine"
    assert results["Health insurance"] == results["Life insurance"] == "look at it"


def test_an_unknown_need_is_not_called_fine(db, founder):
    result = ask(db, founder, "health", **HOUSE)
    assert fact(result, "Gap in life insurance") is None
    assert result["reason_code"] == "cover_not_known"
    alone = ask(db, founder, "health", **{**HOUSE, "relying": 0, "life_cover": 0})
    assert fact(alone, "Gap in life insurance") == 0


def test_a_dear_loan_comes_before_investing(db, founder):
    result = ask(db, founder, "health", dearest_rate=36, years_needed=10, **HOUSE)
    assert "Pay off the loan at 36%" in table(result, "In this order")[0][1]
