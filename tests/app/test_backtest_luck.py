"""Is it luck? Simulations with a known answer first. All prices are made up."""

from __future__ import annotations

import math
from datetime import date

import numpy as np
import pytest

from finbuzz.finance import stats
from finbuzz.quant import store
from finbuzz.quant.robust import beyond, day_ratio, luck
from finbuzz.quant.robust.luck import Tries, counted, measure
from finbuzz.quant.robust.verdict import FIRM_LUCK, LEAST_TRADES, MOST_LUCK, Parts, judge

from .conftest import member
from .quant_help import rules_of

DAYS = 1200


def coin_tosses(seed: int, count: int = 200, *, market: float = 0.0, days: int = DAYS):
    """Accounts that pick shares by chance: part of the market, and noise. Nobody has an edge."""
    chance = np.random.default_rng(seed)
    average = chance.normal(market, 0.01, days)
    part = chance.uniform(0.3, 1.0, count)
    return average, average[:, None] * part + chance.normal(-0.0001, 0.006, (days, count))


def tries_of(lines: np.ndarray) -> Tries:
    return Tries(tuple(day_ratio(line) for line in lines.T), lines.shape[1])


def best(lines: np.ndarray) -> np.ndarray:
    return lines[:, int(np.argmax([day_ratio(line) for line in lines.T]))]


# Coin tosses


@pytest.mark.parametrize("market", [0.0, 0.0008])
def test_the_best_of_200_coin_tosses_is_called_chance(market: float) -> None:
    """Also while all shares rise by 20% a year, where every one of them made money."""
    called = []
    for seed in range(40):
        average, lines = coin_tosses(seed, market=market)
        found = measure(best(lines), tries_of(lines), average=average)
        called.append(found.chance)
    assert sum(c > MOST_LUCK for c in called) >= 38 and min(called) > FIRM_LUCK


def test_without_the_average_share_a_rising_market_would_pass_for_skill() -> None:
    """Why the second question is asked at all."""
    fooled = 0
    for seed in range(20):
        average, lines = coin_tosses(seed, 1, market=0.0012)
        alone = measure(lines[:, 0], Tries((day_ratio(lines[:, 0]),), 1))
        both = measure(lines[:, 0], Tries((day_ratio(lines[:, 0]),), 1), average=average)
        fooled += alone.chance < FIRM_LUCK
        assert both.chance >= alone.chance and both.rest is not None
    assert fooled >= 15


def test_one_coin_toss_passes_as_often_as_the_figure_says() -> None:
    """The chance of luck of a single honest try is right: 5% of them are below 5%."""
    chance = np.random.default_rng(5)
    found = [measure(chance.normal(0, 0.01, 500), Tries((0.0,), 1)).chance for _ in range(600)]
    assert 0.03 <= np.mean(np.array(found) < 0.05) <= 0.075
    assert 0.16 <= np.mean(np.array(found) < 0.20) <= 0.25


def test_a_true_edge_is_found_among_the_coin_tosses() -> None:
    average, lines = coin_tosses(3, 27)
    edge = lines[:, 0] + 0.0012
    lines[:, 0] = edge
    found = measure(edge, tries_of(lines), average=average)
    assert found.chance < FIRM_LUCK and found.tries == 27


# Counting


def test_the_figure_is_the_one_of_the_formula() -> None:
    average, lines = coin_tosses(11, 30)
    ratios = [day_ratio(line) for line in lines.T]
    found = measure(lines[:, 4], Tries(tuple(ratios), 30))
    noise = 1 / math.sqrt(DAYS - 1)
    worth = [
        (stats.best_by_luck(n, min(np.std(ratios[:n], ddof=1), noise)), n) for n in range(2, 31)
    ]
    top, n = max(worth)
    by_hand = 1 - stats.deflated_sharpe(lines[:, 4], n, min(np.std(ratios[:n], ddof=1), noise))
    assert found.own == pytest.approx(by_hand, abs=1e-9)
    assert found.best == pytest.approx(top * math.sqrt(252))


def test_the_chance_can_be_worked_out_again_from_what_is_kept() -> None:
    average, lines = coin_tosses(13, 12)
    line = lines[:, 2] * (np.random.default_rng(1).random(DAYS) < 0.6)
    early = measure(line, tries_of(lines[:, :5]), average=average)
    late = measure(line, tries_of(lines), average=average)
    again = luck.chances(early.shapes, early.days, tries_of(lines))
    assert again.chance == late.chance > early.chance and again.best == late.best


def test_more_tries_never_make_a_result_look_better() -> None:
    average, lines = coin_tosses(2, 60)
    ratios = [day_ratio(line) for line in lines.T]
    # Then forty more that are nearly the same as the first one: they press the spread down.
    chance = np.random.default_rng(1)
    ratios += list(ratios[0] + chance.normal(0, 1e-4, 40))
    seen = [measure(lines[:, 0], Tries(tuple(ratios[:n]), n)).chance for n in range(1, 101)]
    assert all(b >= a - 1e-12 for a, b in zip(seen, seen[1:], strict=False))
    assert seen[59] > seen[4] > seen[0]


def test_one_ruinous_try_does_not_spoil_all_that_come_after() -> None:
    """Rules that trade themselves to death differ from the others by more than luck."""
    _, lines = coin_tosses(8, 12)
    ratios = [day_ratio(line) for line in lines.T]
    calm = measure(lines[:, 3], Tries(tuple(ratios), 12)).chance
    broken = measure(lines[:, 3], Tries((-0.9, *ratios), 13))
    noise = 1 / math.sqrt(DAYS - 1)
    assert broken.best <= stats.best_by_luck(13, noise) * math.sqrt(252) + 1e-9
    assert calm <= broken.chance


def test_tries_without_a_known_ratio_count_as_luck_would_spread_them() -> None:
    line = np.random.default_rng(4).normal(0.0005, 0.01, DAYS)
    alone = measure(line, Tries((day_ratio(line),), 1))
    hidden = measure(line, Tries((day_ratio(line), *[None] * 19), 20))
    assert hidden.chance > alone.chance and hidden.best > 0 == alone.best


def test_the_order_of_the_tries_does_not_hide_the_unknown_ones() -> None:
    line = np.random.default_rng(4).normal(0.0005, 0.01, DAYS)
    own = day_ratio(line)
    late, early = (own, own + 1e-4, *[None] * 98), (*[None] * 98, own, own + 1e-4)
    a, b = (measure(line, Tries(held, 100)) for held in (late, early))
    assert a.chance == pytest.approx(b.chance, rel=0.02) and a.best > 1


def test_a_look_at_the_unseen_days_counts_but_its_ratio_does_not() -> None:
    line = np.random.default_rng(4).normal(0.0009, 0.01, DAYS)
    ratios = tuple(day_ratio(line) + n * 1e-3 for n in range(14))
    before, after = (measure(line, Tries(ratios, 14, looks=n)) for n in (0, 1))
    assert (before.tries, after.tries) == (14, 15)
    assert before.chance < after.chance < before.chance + 0.01
    assert measure(line, Tries(ratios[:1], 1, looks=1)).best == 0


def test_the_same_try_again_chooses_nothing() -> None:
    line = np.random.default_rng(4).normal(0.0005, 0.01, DAYS)
    once, twice = (measure(line, Tries((day_ratio(line),) * n, n)).chance for n in (1, 2))
    assert once == pytest.approx(twice)


def test_days_in_cash_do_not_change_the_answer_much_and_are_told() -> None:
    line = np.random.default_rng(9).normal(0.0012, 0.01, 400)
    waits = np.zeros(1600)
    waits[::4] = line
    ratios = (day_ratio(waits), 0.0, 0.03, -0.02)
    found = measure(waits, Tries(ratios, 4))
    assert (found.days, found.moved) == (1600, 400)
    assert found.own < 0.5


@pytest.mark.parametrize("line", [np.zeros(500), np.r_[np.zeros(490), np.full(10, 0.01)]])
def test_a_flat_line_has_no_figure_and_says_so(line: np.ndarray) -> None:
    found = measure(line, Tries((None,), 1))
    assert found.chance is None and found.why
    assert judge(parts(chance=None)).mark == "not_enough"


def test_what_is_left_without_the_average_share() -> None:
    average = np.random.default_rng(1).normal(0.0005, 0.01, 300)
    held = beyond(0.5 * average + 0.001, average)
    assert held.part == pytest.approx(0.5) and held.returns == pytest.approx(np.full(300, 0.001))
    assert beyond(average, np.where(np.arange(300) == 7, np.nan, average)) is None


def test_the_range_of_a_year_holds_the_truth() -> None:
    line = np.random.default_rng(12).normal(0.0008, 0.01, 1500)
    found = measure(line, Tries((day_ratio(line),), 1)).yearly
    truth = 1.0008**252 * math.exp(-0.5 * 252 * 0.01**2) - 1
    assert found.low < truth < found.high and found.low < found.value < found.high


def test_the_choice_among_worthless_combinations_is_luck() -> None:
    _, lines = coin_tosses(21, 20)
    found = measure(lines[:, 0], tries_of(lines), others=list(lines.T))
    assert found.overfit > 0.25
    assert measure(lines[:, 0], tries_of(lines), others=[lines[:, 0]] * 3).overfit is None


def test_what_the_unseen_days_may_bring() -> None:
    chance = np.random.default_rng(3)
    line = chance.normal(0.0005, 0.01, 1000)
    low, high = luck.expected(line, 250)
    there = [np.prod(1 + chance.normal(line.mean(), line.std(), 250)) - 1 for _ in range(400)]
    assert 0.9 <= np.mean([(low <= t <= high) for t in there]) <= 0.99


# In the saved tries


def test_every_try_of_the_space_counts_and_nobody_elses(db, settings, owner, founder) -> None:
    ravi = member(settings, owner, "ravi@example.com")
    line = np.random.default_rng(6).normal(0.0006, 0.01, DAYS)
    for user, ratios in ((founder, [0.05, 0.01, None, -0.02]), (ravi, [0.3] * 9)):
        with db.space(user.tenant_id) as conn:
            mine = store.save_version(conn, "Mine", rules_of(), "you")
            other = store.save_version(conn, "Other", rules_of(id="other", title="Other"), "you")
            for n, held in enumerate(ratios):
                store.count_try(conn, f"k{n}", (other if n == 1 else mine)["id"], "test", {},
                                date(2025, 1, 1), date(2025, 12, 31), {"sharpe_day": held}, None,
                                None)  # fmt: skip
    with db.space(founder.tenant_id) as conn:
        whole = counted(conn, own="up-and-down")
        assert whole == Tries((0.05, 0.01, None, -0.02), 3)
        assert counted(conn, "other") == Tries((0.01,), 1)
        assert luck.chance(line, conn).tries == 4
        mine = store.versions(conn, "Mine")[0]
        store.count_try(conn, "look", mine["id"], "holdout", {}, date(2026, 1, 1),
                        date(2026, 3, 1), {"sharpe_day": 0.4}, None, None)  # fmt: skip
        assert counted(conn, own="up-and-down") == Tries((0.05, 0.01, None, -0.02), 4, 1)
        assert luck.chance(line, conn).chance >= luck.chance(line, conn, "other").chance


# One word


def parts(**changed: object) -> Parts:
    """A strategy that passes everything."""
    return Parts(**{
        "trades": 80, "years": 5.0, "change": 0.9, "yearly": 0.14, "chance": 0.01,
        "doubled": (0.7, 0.2), "nudged": [(0.8, 0.12)] * 4, "later": [0.5] * 12,
        "walked": (0.6, 0.2, 1.1, 1.3), "regimes": [0.2, 0.1, -0.05], "panel": "PASS",
    } | changed)  # fmt: skip


@pytest.mark.parametrize(
    "changed, mark, says",
    [
        ({}, "holds", ""),
        ({"trades": LEAST_TRADES - 1}, "not_enough", "Fewer than 30 trades"),
        ({"years": 1.9}, "not_enough", "shorter than 2 years"),
        ({"years": 728 / 365}, "holds", ""),  # 1 Jan 2021 to 30 Dec 2022
        ({"trades": 5, "chance": 0.0001}, "not_enough", "Fewer than 30"),
        ({"change": -0.1, "yearly": -0.02}, "chance", "lost money"),
        ({"chance": 0.21}, "chance", "luck alone could"),
        ({"chance": 0.06}, "weak", "above 5%"),
        ({"doubled": (-0.1, -0.2)}, "weak", "the gain is gone"),
        ({"doubled": (0.3, -0.01)}, "weak", "no gain of their own"),
        ({"doubled": None}, "weak", "not checked"),
        ({"nudged": [(0.8, 0.12)] * 3 + [(-0.01, -0.002)]}, "weak", "into a loss"),
        ({"nudged": [(0.8, 0.12)] * 2 + [(0.2, 0.04)] * 2}, "weak", "exact numbers"),
        ({"nudged": []}, "holds", ""),
        ({"nudged": [], "unmoved": 21}, "weak", "more numbers than can be moved"),
        ({"nudged": [(-0.1, -0.1)], "unmoved": 21}, "weak", "into a loss"),
        ({"later": [0.5] * 9 + [-0.1] * 3}, "weak", "Begun on other days"),
        ({"later": [0.5] * 10 + [-0.1] * 2}, "holds", ""),
        ({"later": []}, "weak", "not checked"),
        ({"walked": (-0.1, 0.1, 0.2, 1.0)}, "weak", "lost money"),
        ({"walked": (0.4, -0.1, 0.9, 1.0)}, "weak", "no gain of their own"),
        ({"walked": (0.4, 0.1, 0.4, 1.0)}, "weak", "less than half"),
        ({"walked": None}, "weak", "not checked"),
        ({"regimes": [0.4, -0.1, -0.1]}, "weak", "one kind of market"),
        ({"regimes": [0.4, None, None]}, "weak", "only one kind"),
        ({"regimes": [None] * 3}, "weak", "Nobody can say"),
        ({"panel": "WARN"}, "weak", "missing"),
        ({"unseen": (True, 0.1, True)}, "holds", ""),
        ({"unseen": (True, 0.1, None)}, "holds", ""),
        ({"unseen": (True, -0.35, True)}, "weak", "no gain of their own"),
        ({"unseen": (True, 0.01, False)}, "weak", "worse than the tested days"),
        ({"unseen": (True, None, None)}, "weak", "Nobody can say whether"),
        ({"unseen": (False, 0.5, True)}, "weak", "known already"),
        ({"unseen": (False, None, None)}, "weak", "known already"),
    ],
)  # fmt: skip
def test_the_rules_of_the_word(changed: dict, mark: str, says: str) -> None:
    found = judge(parts(**changed))
    assert found.mark == mark and says in " ".join(found.reasons)
    assert (mark == "holds") == (not found.reasons)


def test_no_word_sounds_like_leave_to_trade() -> None:
    for changed in ({}, {"chance": 0.3}, {"trades": 3}, {"panel": "WARN"}):
        found = judge(parts(**changed))
        said = " ".join([found.word, *found.reasons, *(c.why for c in found.checks)]).lower()
        assert not any(w in said for w in ("safe", "ready", "go live", "deploy", "should buy"))
