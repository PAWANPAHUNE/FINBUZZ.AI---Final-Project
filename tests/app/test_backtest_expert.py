"""The score of the original skill, and the four questions that it leaves out (UD-01)."""

from __future__ import annotations

from decimal import Decimal as D

import numpy as np
import pytest

from finbuzz.quant import engine, spec
from finbuzz.services.backtest import expert
from finbuzz.services.backtest.expert import Eight, eight, score

from .original_scripts import original
from .quant_help import free_rules, no_charges, prices, rules_of
from .service_help import run_capability
from .test_backtest_robust_service import checked, told
from .test_backtest_service import RULES, asked, backtested, fact, market, table

OURS = {"DEPLOY": "GOOD", "REFINE": "FAIR", "ABANDON": "POOR"}
GOOD = Eight(210, 55.0, 4.0, 2.0, 15.0, 10, 3, True)
EDGES = [
    GOOD, GOOD._replace(trades=29), GOOD._replace(trades=30), GOOD._replace(trades=99),
    GOOD._replace(trades=100), GOOD._replace(trades=199), GOOD._replace(worst_fall=20.0),
    GOOD._replace(worst_fall=49.99), GOOD._replace(worst_fall=50.0), GOOD._replace(years=4),
    GOOD._replace(years=5), GOOD._replace(years=9), GOOD._replace(numbers=6),
    GOOD._replace(numbers=7), GOOD._replace(numbers=8), GOOD._replace(has_slippage=False),
    GOOD._replace(won_percent=40.0, average_win=3.0, average_loss=2.0),  # Exactly nothing.
    GOOD._replace(won_percent=30.0), GOOD._replace(won_percent=95.0, worst_fall=3.0),
    GOOD._replace(won_percent=100.0, average_loss=0.0), GOOD._replace(average_win=1e-9),
    GOOD._replace(won_percent=0.0, average_win=0.0), Eight(0, 0.0, 0.0, 0.0, 0.0, 0, 0, True),
    GOOD._replace(average_loss=1e-320, won_percent=99.0),
]  # fmt: skip


def by_the_original(of: Eight, most_fall: float) -> dict:
    return original("backtest-expert", "evaluate_backtest").evaluate(*of, most_fall)


def same(of: Eight, most_fall: float = 50) -> None:
    theirs, ours = by_the_original(of, most_fall), score(of, most_fall)
    assert ours.total == theirs["total_score"], of
    assert list(ours.points) == [d["score"] for d in theirs["dimensions"]], of
    assert ours.decision == OURS.get(theirs["decision"], theirs["decision"]), of
    assert ours.blocks == theirs["blocking_reasons"], of
    assert sorted(ours.flags) == sorted(f["id"] for f in theirs["red_flags"]), of
    assert ours.expectancy == theirs["expectancy"] and ours.profit_factor == theirs["profit_factor"]


@pytest.mark.parametrize("of", EDGES)
def test_the_score_is_that_of_the_original_at_every_limit(of: Eight) -> None:
    same(of)
    same(of, 10)


def test_the_score_is_that_of_the_original_on_2000_random_figures() -> None:
    chance = np.random.default_rng(3)
    for _ in range(2000):
        same(Eight(
            int(chance.integers(0, 260)), round(float(chance.uniform(0, 100)), 2),
            round(float(chance.uniform(0, 9)), 2), round(float(chance.uniform(0, 9)), 2),
            round(float(chance.uniform(0, 60)), 2), int(chance.integers(0, 13)),
            int(chance.integers(0, 10)), bool(chance.integers(0, 2))),
            float(chance.choice([5, 25, 50])))  # fmt: skip


# The eight figures of a test, by hand


def test_the_eight_figures_come_from_the_test() -> None:
    """Bought at 100 and sold at 110: +10%. Bought at 100 and sold at 95: -5%."""
    calm, rise, fall = (100, 100, 100, 100), (100, 110, 100, 110), (100, 100, 90, 95)
    rows = [calm, rise, (110, 110, 110, 110), calm, fall, (95, 95, 95, 95)]
    rules = free_rules(enter="price == 100", exit={"after_days": 1}, params={},
                       size={"weight_percent": 50},
                       limits={"positions": 2, "most_in_one_percent": 50})  # fmt: skip
    tested = engine.run(rules, prices({"ONE": rows}), cash=D(10_000), bill=no_charges)
    made = eight(rules, tested, 4.9)
    assert made[:4] == (2, 50.0, pytest.approx(10), pytest.approx(5)) and made.years == 4
    # 5,000 became 5,500, so 10,500; then half of that lost a tenth, to 90, and closed at 95.
    shares = tested.trades[1].quantity
    assert made.worst_fall == pytest.approx(100 * float(shares * 5) / 10_500)


def test_years_are_whole_ones_that_are_over() -> None:
    held = prices({"ONE": [(100, 101, 99, 100)] * 30})
    rules = rules_of()
    tested = engine.run(rules, held, cash=D(1000), bill=no_charges)
    whole = {years: eight(rules, tested, years).years for years in (4.97, 4.99, 5.0, 0.4)}
    assert whole == {4.97: 4, 4.99: 5, 5.0: 5, 0.4: 0}


def test_every_number_and_the_slippage_are_told() -> None:
    held = prices({"ONE": [(100, 101, 99, 100)] * 30})
    plain = spec.plain(rules_of())
    for more, numbers, slips in (
        ({"enter": "close > sma(close, 50) and rsi(close, 14) < 30"}, 5, True),
        ({"costs": {"slippage_bps": 0}}, None, False),
    ):
        rules = spec.build(plain | more)
        tested = engine.run(rules, held, cash=D(1000), bill=no_charges)
        made = eight(rules, tested, 1)
        assert made.has_slippage is slips
        if numbers:
            assert made.numbers == len(expert.dials(rules).held) >= 3


def test_numbers_that_cannot_be_moved_are_still_numbers() -> None:
    """The rules that are easiest to fit to the past must not look like rules without a number."""
    many = " and ".join(f"close > sma(close, {n}) * 1.0{n % 9 + 1}" for n in range(11, 21))
    rules = rules_of(enter=many)
    held = prices({"ONE": [(100, 101, 99, 100)] * 30})
    tested = engine.run(rules, held, cash=D(1000), bill=no_charges)
    assert eight(rules, tested, 6).numbers >= 19 and expert.dials(rules).unnamed >= 19
    assert "over_optimized" in score(eight(rules, tested, 6)).flags


# UD-01: what the score leaves out


def test_ud01_a_perfect_score_is_not_called_good_without_the_four_questions() -> None:
    assert score(GOOD).decision == "GOOD" and score(GOOD).total >= 70
    asked = expert.left_out("PASS", 0.4, None)
    assert [passed for _, passed, _ in asked] == [None, True, True, True]


@pytest.mark.parametrize("panel, doubled, at", [("WARN", 0.4, 1), ("INSUFFICIENT_DATA", 0.4, 1),
                                                ("PASS", -0.01, 3), ("PASS", 0.0, 3)])  # fmt: skip
def test_ud01_a_biased_test_fails_its_question(panel: str, doubled: float, at: int) -> None:
    assert expert.left_out(panel, doubled, None)[at][1] is False


@pytest.mark.parametrize(
    "spent, answer",
    [((True, 0.1, True), True), ((True, -0.1, True), False), ((True, 0.1, False), False),
     ((False, None, None), None), (None, None)],
)  # fmt: skip
def test_ud01_only_a_first_look_answers_for_the_unseen_days(spent, answer) -> None:
    assert expert.left_out("PASS", 0.4, None, spent)[0][1] is answer


def test_ud01_shares_that_a_person_chose_are_never_called_whole() -> None:
    assert expert.left_out("PASS", 0.4, None, picked=True)[1][1] is None
    assert expert.left_out("WARN", 0.4, None, picked=True)[1][1] is False


def test_ud01_the_page_says_what_was_not_checked(db, founder, monkeypatch) -> None:
    monkeypatch.setattr(expert, "eight", lambda *_: GOOD)
    done = backtested(db, founder)
    run = run_capability(db, founder, "backtest.expert", {"run": done["id"]}, data=market())
    page = told(run)
    assert page["data"]["of_the_score"] == "GOOD" and page["data"]["total"] >= 70
    assert fact(run, "Decision") == "Needs more checks"
    assert table(run, "What this score leaves out")[0][1] == "not known"
    checked(db, founder)
    again = run_capability(db, founder, "backtest.expert", {"run": done["id"]}, data=market())
    assert table(again, "What this score leaves out")[0][1] in ("passed", "not passed")


def test_ud01_a_share_that_is_missing_is_told(db, founder) -> None:
    fake = market()
    fake._rows["IN", "EEL"] = []
    done = backtested(db, founder, data=fake)
    run = run_capability(db, founder, "backtest.expert", {"run": done["id"]}, data=fake)
    assert table(run, "What this score leaves out")[1][1] == "not passed"


def test_no_word_of_the_original_sounds_like_leave_to_trade(db, founder) -> None:
    done = backtested(db, founder)
    run = run_capability(db, founder, "backtest.expert", {"run": done["id"]}, data=market())
    said = str(run["result"]).lower()
    assert "deploy" not in said and "abandon" not in said
    then = told(done)["data"]["summary"]
    assert fact(run, "Finished trades") == then["trades"]
    assert fact(run, "Trades that won") == pytest.approx(100 * then["winning"], abs=0.006)
    assert fact(run, "Worst fall") == pytest.approx(-100 * then["worst_fall"], abs=0.006)


def test_the_deepest_fall_a_person_accepts(db, founder) -> None:
    done = backtested(db, founder, asked(RULES))
    given = {"run": done["id"], "most_fall": 0.01}
    run = run_capability(db, founder, "backtest.expert", given, data=market())
    assert "risk_limit_exceeded" in told(run)["data"]["blocks"]
