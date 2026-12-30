"""Options, bonds and tests of luck, against other libraries and sums worked out another way."""

from __future__ import annotations

import math
from datetime import date, timedelta
from itertools import combinations, pairwise

import numpy as np
import pytest
from scipy.integrate import quad
from scipy.stats import norm, skew

from finbuzz.finance import bonds, options, stats
from finbuzz.finance.bonds import Bond
from finbuzz.finance.options import Leg, NoVolatility, black_76, black_scholes, greeks, outcome

CASES = [
    ("call", 42, 40, 0.5, 0.10, 0.20, 0.0), ("put", 42, 40, 0.5, 0.10, 0.20, 0.0),
    ("call", 24000, 24500, 7 / 365, 0.065, 0.13, 0.012), ("put", 100, 130, 2, 0.03, 0.45, 0.02),
]  # fmt: skip


def by_integral(kind, spot, strike, years, rate, volatility, dividend) -> float:
    """The average payoff over every possible end price, discounted: no closed formula."""
    sign = 1 if kind == "call" else -1
    drift = (rate - dividend - volatility**2 / 2) * years
    spread = volatility * math.sqrt(years)

    def part(z: float) -> float:
        end = spot * math.exp(drift + spread * z)
        return max(sign * (end - strike), 0) * norm.pdf(z)

    edge = (math.log(strike / spot) - drift) / spread
    total = quad(part, -12, edge, epsabs=1e-11)[0] + quad(part, edge, 12, epsabs=1e-11)[0]
    return math.exp(-rate * years) * total


@pytest.mark.parametrize("case", CASES)
def test_option_prices_match_the_average_payoff(case) -> None:
    assert black_scholes(*case) == pytest.approx(by_integral(*case), rel=1e-7)


def test_the_textbook_option() -> None:
    # Hull, Options, Futures and Other Derivatives: 42, 40, 10%, 20%, six months: 4.76 and 0.81.
    assert round(black_scholes(*CASES[0]), 2) == 4.76
    assert round(black_scholes(*CASES[1]), 2) == 0.81


def test_calls_and_puts_fit_together_and_expire_at_their_worth() -> None:
    call, put = (black_76(k, 100, 95, 0.4, 0.06, 0.3) for k in ("call", "put"))
    assert call - put == pytest.approx(math.exp(-0.06 * 0.4) * 5)
    assert black_scholes("call", 110, 100, 0, 0.06, 0.3) == 10
    assert black_scholes("put", 110, 100, 0, 0.06, 0.3) == 0


@pytest.mark.parametrize("case", CASES)
def test_greeks_match_small_steps(case) -> None:
    kind, spot, strike, years, rate, vol, div = case
    made, h = greeks(*case), spot * 1e-4

    def worth(s=spot, y=years, r=rate, v=vol) -> float:
        return black_scholes(kind, s, strike, y, r, v, div)

    up, down = worth(s=spot + h), worth(s=spot - h)
    assert made.delta == pytest.approx((up - down) / (2 * h), rel=1e-5)
    assert made.gamma == pytest.approx((up - 2 * worth() + down) / h**2, rel=1e-3)
    assert made.vega == pytest.approx((worth(v=vol + 1e-5) - worth(v=vol - 1e-5)) / 2e-3, rel=1e-5)
    assert made.rho == pytest.approx((worth(r=rate + 1e-5) - worth(r=rate - 1e-5)) / 2e-3, rel=1e-5)
    day = 1e-6
    slope = (worth(y=years - day) - worth(y=years + day)) / (2 * day)
    assert made.theta == pytest.approx(slope / 365, rel=1e-4)


@pytest.mark.parametrize("case", CASES)
def test_implied_volatility_finds_the_volatility_again(case) -> None:
    kind, spot, strike, years, rate, vol, div = case
    price = black_scholes(*case)
    found = options.implied_volatility(kind, price, spot, strike, years, rate, div)
    assert found == pytest.approx(vol, abs=1e-6)


@pytest.mark.parametrize("price", [0, 1.9, 42.1, float("nan")])
def test_a_price_that_cannot_be_has_no_volatility(price) -> None:
    with pytest.raises(NoVolatility):
        options.implied_volatility("call", price, 42, 40, 0.5, 0.0)


def test_a_bull_spread_has_two_limits_and_one_break_even() -> None:
    legs = [Leg("call", 75, 200, 24000), Leg("call", -75, 90, 24300)]
    made = outcome(legs)
    assert made.most_loss == -110 * 75 and made.most_profit == 190 * 75
    assert made.break_evens == pytest.approx((24110,))
    assert options.payoff(legs, 24200) == 90 * 75


def test_combinations_without_a_limit_say_so() -> None:
    short = outcome([Leg("call", -1, 5, 100), Leg("put", -1, 4, 100)])
    assert short.most_loss is None and short.most_profit == 9
    assert short.break_evens == pytest.approx((91, 109))
    covered = outcome([Leg("future", 1, 100), Leg("call", -1, 5, 110)])
    assert covered.most_profit == 15 and covered.most_loss == -95
    assert covered.break_evens == pytest.approx((95,))
    condor = outcome([Leg("put", 1, 1, 90), Leg("put", -1, 3, 95), Leg("call", -1, 3, 105),
                      Leg("call", 1, 1, 110)])  # fmt: skip
    assert (condor.most_profit, condor.most_loss) == (4, -1)
    assert condor.break_evens == pytest.approx((91, 109))


# Bonds


def test_a_bond_on_a_coupon_day_matches_the_annuity_formula() -> None:
    bond, on = Bond(0.07, date(2036, 1, 15)), date(2026, 1, 15)
    # Twenty half-years at 3.25%: 3.5 x (1 - v^20) / 0.0325 + 100 v^20.
    v = 1.0325**-20
    assert bonds.price(bond, on, 0.065) == pytest.approx(3.5 * (1 - v) / 0.0325 + 100 * v)
    assert bonds.accrued(bond, on) == 0
    assert bonds.price(bond, on, 0.07) == pytest.approx(100)


def test_between_coupons_the_seller_gets_the_interest() -> None:
    bond = Bond(0.0718, date(2033, 8, 14))
    on = date(2026, 5, 20)  # 96 days of 180 since 14 February, by months of 30 days
    assert bonds.accrued(bond, on) == pytest.approx(3.59 * 96 / 180)
    clean = bonds.price(bond, on, 0.068)
    assert bonds.full_price(bond, on, 0.068) - clean == pytest.approx(3.59 * 96 / 180)
    assert bonds.yield_to_maturity(bond, on, clean) == pytest.approx(0.068, abs=1e-9)
    assert bonds.accrued(bond, on, actual=True) == pytest.approx(3.59 * 95 / 181)


def test_coupon_days_keep_the_end_of_the_month() -> None:
    held = bonds.periods(Bond(0.08, date(2027, 8, 31)), date(2026, 3, 1))
    assert held.before == date(2026, 2, 28)
    assert held.coming == (date(2026, 8, 31), date(2027, 2, 28), date(2027, 8, 31))


def test_duration_and_convexity_match_small_steps() -> None:
    bond, on, y, h = Bond(0.0718, date(2033, 8, 14)), date(2026, 5, 20), 0.068, 1e-4
    made = bonds.moves(bond, on, y)
    now, up, down = (bonds.full_price(bond, on, y + d) for d in (0, h, -h))
    assert made.modified == pytest.approx((down - up) / (2 * h * now), rel=1e-5)
    assert made.convexity == pytest.approx((up - 2 * now + down) / (h * h * now), rel=1e-4)
    real = bonds.full_price(bond, on, y + 0.01) / now - 1
    assert made.change(0.01) == pytest.approx(real, abs=1e-4)
    zero = bonds.moves(Bond(0, date(2031, 1, 15)), date(2026, 1, 15), 0.07)
    assert zero.macaulay == pytest.approx(5)


def test_a_ladder_shows_each_year() -> None:
    held = [(Bond(0.07, date(2027, 6, 1)), 100000), (Bond(0.08, date(2028, 6, 1), 1), 50000)]
    rungs = bonds.ladder(held, date(2026, 7, 1))
    assert [(r.year, r.money, r.interest) for r in rungs] == [
        (2026, 0, 3500), (2027, 100000, 7500), (2028, 50000, 4000)
    ]  # fmt: skip


def test_a_bond_that_is_over_or_a_silly_price_is_refused() -> None:
    with pytest.raises(ValueError, match="matured"):
        bonds.price(Bond(0.07, date(2026, 1, 1)), date(2026, 1, 1), 0.07)
    with pytest.raises(ValueError, match="above zero"):
        bonds.yield_to_maturity(Bond(0.07, date(2030, 1, 1)), date(2026, 1, 1), 0)


# Luck


def series(n=300, seed=5) -> np.ndarray:
    chance = np.random.default_rng(seed)
    noise = chance.normal(0.05, 1, n)
    return noise + 0.4 * np.concatenate([[0], noise[:-1]])


@pytest.mark.parametrize("lags", [0, 5])
def test_the_mean_test_matches_statsmodels(lags) -> None:
    import statsmodels.api as sm

    values = series()
    fit = sm.OLS(values, np.ones(len(values))).fit(cov_type="HAC", cov_kwds={"maxlags": lags})
    made = stats.mean_test(values, lags)
    assert made.t == pytest.approx(fit.tvalues[0]) and made.p == pytest.approx(fit.pvalues[0])


def test_false_discoveries_match_statsmodels_and_autocorrelation_too() -> None:
    from statsmodels.stats.multitest import multipletests
    from statsmodels.tsa.stattools import acf

    # The fourth is above its own line but is kept because the fifth passes.
    chances = [0.30, 0.001, 0.012, 0.045, 0.028, 0.039]
    kept = multipletests(chances, 0.05, method="fdr_bh")[0].tolist()
    assert stats.false_discoveries(chances) == kept
    assert stats.false_discoveries([0.2, 0.9]) == [False, False]
    assert stats.autocorrelation(series(), 5) == pytest.approx(acf(series(), nlags=5)[1:].tolist())


def test_the_bootstrap_matches_the_theory_and_repeats_itself() -> None:
    values = np.random.default_rng(1).normal(0, 1, 400)
    made = stats.bootstrap(values, np.mean)
    half = 1.96 * values.std(ddof=1) / 20
    assert made.high - made.low == pytest.approx(2 * half, rel=0.06)
    assert stats.bootstrap(values, np.mean) == made
    # Values that run together need blocks: single draws look too certain.
    runs = np.repeat(np.random.default_rng(2).normal(0, 1, 40), 10)
    single, blocks = (stats.bootstrap(runs, np.mean, block=b) for b in (1, 20))
    assert blocks.high - blocks.low > 2 * (single.high - single.low)


def test_the_deflated_ratio_matches_the_published_example() -> None:
    # Bailey and Lopez de Prado (2014): yearly 2.5 over 1,250 days, 100 tries whose yearly ratios
    # have a variance of 0.5, skew -3 and kurtosis 10. They get 0.1132 and 0.9004.
    luck = stats.best_by_luck(100, math.sqrt(0.5 / 250))
    assert luck == pytest.approx(0.1132, abs=1e-4)
    chance = stats.sharpe_chance(2.5 / math.sqrt(250), 1250, -3, 10, luck)
    assert chance == pytest.approx(0.9004, abs=1e-4)


def test_more_tries_make_the_same_result_less_certain() -> None:
    values = np.random.default_rng(3).normal(0.1, 1, 500)
    few, many = (stats.deflated_sharpe(values, n, 0.05) for n in (2, 1000))
    assert few > many
    ratio = values.mean() / values.std(ddof=1)
    kurt = float(((values - values.mean()) ** 4).mean() / values.var() ** 2)
    again = stats.sharpe_chance(ratio, 500, float(skew(values)), kurt, stats.best_by_luck(2, 0.05))
    assert few == pytest.approx(again)


def test_too_few_or_missing_values_are_refused() -> None:
    for bad in ([1, 2], [1.0] * 30, [*range(30), math.nan]):
        with pytest.raises(ValueError):
            stats.mean_test(bad)


@pytest.mark.parametrize(
    ("maturity", "on", "part"),
    [
        # Coupon days 28 Feb and 31 Aug. Every month has 30 days, so the last day is the 30th.
        (date(2033, 8, 31), date(2026, 8, 30), 180 / 180),
        (date(2033, 8, 31), date(2026, 3, 1), 1 / 180),
        (date(2033, 2, 28), date(2026, 8, 31), 0),
        (date(2033, 2, 28), date(2026, 9, 1), 1 / 180),
        # Not a last day of the month, but February is too short for it.
        (date(2033, 8, 30), date(2026, 3, 1), 1 / 180),
        (date(2034, 8, 14), date(2026, 5, 31), 106 / 180),
    ],
)
def test_months_of_30_days_as_indian_government_bonds_count(maturity, on, part) -> None:
    assert bonds.passed(Bond(0.07, maturity), on) == pytest.approx(part)


def test_no_more_than_one_coupon_is_ever_earned() -> None:
    for maturity in (date(2033, 8, 31), date(2033, 2, 28), date(2032, 2, 29), date(2033, 8, 30),
                     date(2033, 8, 29), date(2034, 8, 14)):  # fmt: skip
        parts = [bonds.passed(Bond(0.07, maturity), date(2025, 1, 1) + timedelta(d))
                 for d in range(800)]  # fmt: skip
        assert min(parts) == 0 and max(parts) <= 1
        # It grows every day, or stands still on the 31st, and falls only on a coupon day.
        falls = sum(b < a for a, b in pairwise(parts))
        assert falls in (4, 5)


# Overfitting


def _by_hand(table: np.ndarray, blocks: int) -> float:
    """The definition, one choice at a time, without any shortcut."""
    size = len(table) // blocks
    parts = [table[len(table) - size * blocks :][i * size : (i + 1) * size] for i in range(blocks)]
    below, count = 0, 0
    for chosen in combinations(range(blocks), blocks // 2):
        inside = np.vstack([parts[i] for i in chosen])
        outside = np.vstack([parts[i] for i in range(blocks) if i not in chosen])
        best = int(np.argmax(inside.mean(0) / inside.std(0, ddof=1)))
        ratios = outside.mean(0) / outside.std(0, ddof=1)
        rank = (ratios < ratios[best]).sum() + 1
        below += rank / (table.shape[1] + 1) <= 0.5
        count += 1
    return below / count


def test_the_chance_of_overfitting_follows_its_definition() -> None:
    chance = np.random.default_rng(5)
    for tries, days in ((2, 60), (7, 83), (10, 120)):
        table = chance.normal(0.0002, 0.01, (days, tries))
        assert stats.overfitting(table, blocks=6) == pytest.approx(_by_hand(table, 6))


def test_luck_is_told_from_an_edge() -> None:
    chance = np.random.default_rng(11)
    noise = [stats.overfitting(chance.normal(0, 0.01, (480, 20)), blocks=8) for _ in range(40)]
    assert 0.4 < np.mean(noise) < 0.6
    real = chance.normal(0, 0.01, (480, 20))
    real[:, 3] += 0.004
    assert stats.overfitting(real, blocks=8) < 0.02


def test_overfitting_needs_enough_to_compare() -> None:
    table = np.random.default_rng(1).normal(0, 1, (100, 4))
    for wrong, blocks in ((table[:, :1], 8), (table, 7), (table[:10], 8), (table * np.nan, 8),
                          (np.column_stack([table, np.ones(100)]), 8)):  # fmt: skip
        with pytest.raises(ValueError):
            stats.overfitting(wrong, blocks=blocks)
