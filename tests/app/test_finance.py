"""Returns, risk and indicators, against hand-worked, published and library values."""

from __future__ import annotations

import math
from datetime import date

import numpy as np
import pandas as pd
import pytest
import statsmodels.api as sm
from scipy import stats as sp

from finbuzz.finance import indicators as ind
from finbuzz.finance import returns, risk


def prices(*values: float, start: str = "2026-01-01", freq: str = "D") -> pd.Series:
    return pd.Series(
        values, index=pd.date_range(start, periods=len(values), freq=freq), dtype=float
    )


@pytest.fixture(scope="module")
def walk() -> pd.DataFrame:
    """Made-up bars with a fixed seed."""
    rng = np.random.default_rng(7)
    close = 100 * np.exp(np.cumsum(rng.normal(0.0004, 0.012, 600)))
    first = close * np.exp(rng.normal(0, 0.004, 600))
    high = np.maximum(first, close) * (1 + rng.uniform(0, 0.01, 600))
    low = np.minimum(first, close) * (1 - rng.uniform(0, 0.01, 600))
    return pd.DataFrame(
        {"open": first, "high": high, "low": low, "close": close,
         "volume": rng.integers(1000, 9000, 600).astype(float)},
        index=pd.bdate_range("2023-01-02", periods=600),
    )  # fmt: skip


# Returns


def test_growth_rates_match_hand_worked_values() -> None:
    assert returns.cagr(100, 121, 2) == pytest.approx(0.10)
    assert returns.lump_sum(100_000, 0.12, 10) == pytest.approx(310_584.82, abs=0.01)
    assert returns.real(0.12, 0.06) == pytest.approx(0.0566037736)
    with pytest.raises(ValueError):
        returns.cagr(0, 100, 1)


def test_xirr_matches_the_known_example() -> None:
    # The example of Excel's XIRR help, from memory; the page was not fetched.
    days = [date(2008, 1, 1), date(2008, 3, 1), date(2008, 10, 30), date(2009, 2, 15),
            date(2009, 4, 1)]  # fmt: skip
    flows = list(zip(days, [-10000, 2750, 4250, 3250, 2750], strict=True))
    assert returns.xirr(flows) == pytest.approx(0.373362535, abs=1e-8)
    # A year is 365 days, so a loss of half in one year is exactly -50%.
    assert returns.xirr([(date(2025, 1, 1), -100), (date(2026, 1, 1), 50)]) == pytest.approx(-0.5)


def test_xirr_says_when_there_is_no_single_rate() -> None:
    # -100, +230, -132 a year apart fits both 10% and 20%.
    years = [date(2025, 1, 1), date(2026, 1, 1), date(2027, 1, 1)]
    with pytest.raises(returns.NoRate, match="more than one") as two:
        returns.xirr(list(zip(years, [-100, 230, -132], strict=True)))
    assert two.value.rates == pytest.approx((0.10, 0.20))
    with pytest.raises(returns.NoRate, match="no yearly rate"):
        returns.xirr(list(zip(years, [-100, 100, -100], strict=True)))
    with pytest.raises(returns.NoRate, match="went in"):
        returns.xirr([(years[0], 100), (years[1], 5)])
    with pytest.raises(returns.NoRate, match="same day"):
        returns.xirr([(years[0], -100), (years[0], 110)])


def test_xirr_says_when_a_yearly_rate_makes_no_sense() -> None:
    day = date(2026, 1, 1)
    with pytest.raises(returns.NoRate, match="time is too short"):
        returns.xirr([(day, -100), (date(2026, 1, 4), 112)])
    with pytest.raises(returns.NoRate, match="time is too short"):
        returns.xirr([(day, -100), (date(2026, 1, 4), 80)])
    with pytest.raises(returns.NoRate, match="almost everything"):
        returns.xirr([(day, -100_000), (date(2027, 1, 1), 1)])


def test_time_weighting_ignores_when_money_was_added() -> None:
    # +10%, then 1000 added, then +20%: 1.1 x 1.2 - 1 = 32%.
    assert returns.twr([(100, 0), (110, 1000), (1332, 0)]) == pytest.approx(0.32)
    with pytest.raises(ValueError, match="empty"):
        returns.twr([(100, -100), (5, 0)])


def test_rolling_returns_start_on_the_same_day_of_an_earlier_year() -> None:
    held = pd.Series([100.0, 110, 121, 90], index=pd.to_datetime(
        ["2024-01-01", "2025-01-01", "2026-01-01", "2026-06-01"]))  # fmt: skip
    found = returns.rolling(held, 1)
    assert list(found.index.year) == [2025, 2026, 2026]
    assert found.to_numpy() == pytest.approx([0.10, 0.10, 90 / 110 - 1])
    assert returns.rolling(held, 5).empty


# Risk


def test_volatility_and_downside_match_hand_worked_values() -> None:
    assert risk.volatility([0.01, -0.01], 252) == pytest.approx(0.0141421356 * math.sqrt(252))
    assert risk.volatility([0.01, 0.01, 0.01], 252) == 0
    # Only -2% counts, over four periods: sqrt(0.0004 / 4) = 1%.
    assert risk.downside([0.01, -0.02, 0.03, 0.0], 1) == pytest.approx(0.01)
    with pytest.raises(risk.TooShort):
        risk.volatility([0.01], 252)
    with pytest.raises(ValueError, match="missing"):
        risk.volatility([0.01, float("nan")], 252)


def test_a_drawdown_has_its_dates() -> None:
    fell = risk.max_drawdown(prices(100, 120, 90, 110, 120, 119))
    assert fell == risk.Drawdown(-0.25, date(2026, 1, 2), date(2026, 1, 3), date(2026, 1, 5))
    assert risk.max_drawdown(prices(100, 120, 90)).back is None
    assert risk.max_drawdown(prices(1, 2, 3)).depth == 0


def test_a_fall_from_the_very_start_counts() -> None:
    # 20% down on the first day and up again: the high was the money put in.
    assert risk.worst_fall([-0.2, 0.01, 0.01]) == pytest.approx(-0.2)
    assert risk.worst_fall([0.1, -0.5, 0.2]) == pytest.approx(-0.5)
    assert risk.worst_fall([0.01, 0.02]) == 0
    with pytest.raises(ValueError):
        risk.worst_fall([-1.5, 0.1])


def test_the_tail_counts_the_worst_periods() -> None:
    # 100 returns of -1% to -100%: the worst five are 96..100, so VaR is 96% and ES 98%.
    worst = [-i / 100 for i in range(1, 101)]
    assert risk.var_historical(worst, 0.95) == pytest.approx(0.96)
    assert risk.shortfall_historical(worst, 0.95) == pytest.approx(0.98)
    with pytest.raises(risk.TooShort):
        risk.var_historical(worst[:5])


def test_the_bell_curve_tail_agrees_with_a_simulation() -> None:
    drawn = sp.norm(0.001, 0.02).ppf((np.arange(400_000) + 0.5) / 400_000)
    assert risk.var_normal(drawn, 0.99) == pytest.approx(0.02 * 2.32634787 - 0.001, abs=1e-5)
    assert risk.shortfall_normal(drawn, 0.99) == pytest.approx(
        risk.shortfall_historical(drawn, 0.99), abs=1e-4
    )


def test_market_measures_agree_with_a_regression(walk: pd.DataFrame) -> None:
    market = returns.simple(walk["close"])
    noise = pd.Series(np.random.default_rng(1).normal(0, 0.004, len(market)), market.index)
    mine = 0.0001 + 1.3 * market + noise
    fitted = sm.OLS(mine, sm.add_constant(market)).fit()
    assert risk.beta(mine, market) == pytest.approx(fitted.params.iloc[1])
    assert risk.correlation(mine, market) ** 2 == pytest.approx(fitted.rsquared)
    assert risk.tracking_error(mine, market, 250) == pytest.approx(
        (mine - market).std() * math.sqrt(250)
    )
    # Days that only one side has are not compared.
    late = mine.iloc[50:]
    assert risk.beta(late, market) == pytest.approx(risk.beta(late, market.iloc[50:]))


def test_ratios_match_hand_worked_values_and_refuse_a_flat_price() -> None:
    # Mean 1%, spread 1% each period.
    made = [0.0, 0.01, 0.02]
    assert risk.sharpe(made, 4) == pytest.approx(2.0)
    # Mean 0.5%, only -1% below zero of two: downside sqrt(0.0001 / 2).
    assert risk.sortino([0.02, -0.01], 1) == pytest.approx(0.005 / math.sqrt(0.00005))
    assert risk.calmar(0.12, -0.24) == pytest.approx(0.5)
    with pytest.raises(risk.TooShort, match="never change"):
        risk.sharpe([0.01] * 30, 252)
    with pytest.raises(risk.TooShort):
        risk.calmar(0.1, 0)


def test_concentration_and_exit_days() -> None:
    assert risk.concentration([1, 1, 1, 1]) == pytest.approx(0.25)
    assert risk.concentration([5]) == 1
    # 1,000 shares at 10% of 2,000 a day is 5 days; one share more needs a sixth.
    assert (risk.days_to_exit(1000, 2000, 0.1), risk.days_to_exit(1001, 2000, 0.1)) == (5, 6)
    with pytest.raises(ValueError):
        risk.days_to_exit(10, 0, 0.1)


def test_risk_shares_add_up_and_follow_the_risky_holding(walk: pd.DataFrame) -> None:
    calm = returns.simple(walk["close"])
    wild = pd.Series(np.random.default_rng(3).normal(0, 0.03, len(calm)), calm.index)
    both = pd.DataFrame({"calm": calm, "wild": wild})
    parts = risk.risk_shares([0.5, 0.5], both)
    assert parts.sum() == pytest.approx(1) and parts[1] > 0.8
    mix = risk.portfolio_returns([0.5, 0.5], both)
    assert mix.to_numpy() == pytest.approx((0.5 * calm + 0.5 * wild).to_numpy())


# Indicators

# A well-known worked RSI example over 14 days, from memory; the page was not fetched.
QQQQ = (
    44.3389, 44.0902, 44.1497, 43.6124, 44.3278, 44.8264, 45.0955, 45.4245, 45.8433, 46.0826,
    45.8931, 46.0328, 45.6140, 46.2820, 46.2820, 46.0028, 46.0328, 46.4116, 46.2222, 45.6439,
    46.2122, 46.2521, 45.7137, 46.4515, 45.7835, 45.3548, 44.0288, 44.1783, 44.2181, 44.5672,
    43.4205, 42.6628, 43.1314,
)  # fmt: skip


def test_rsi_matches_the_published_example() -> None:
    found = ind.rsi(prices(*QQQQ))
    assert found.iloc[:14].isna().all()
    assert found.iloc[14:].round(2).tolist() == [
        70.53, 66.32, 66.55, 69.41, 66.36, 57.97, 62.93, 63.26, 56.06, 62.38, 54.71, 50.42, 39.99,
        41.46, 41.87, 45.46, 37.30, 33.08, 37.77,
    ]  # fmt: skip


def test_rsi_at_its_ends() -> None:
    assert ind.rsi(prices(*range(1, 30))).iloc[-1] == 100
    assert ind.rsi(prices(*range(30, 1, -1))).iloc[-1] == 0
    assert ind.rsi(prices(*[5.0] * 20)).iloc[-1] == 50


def test_averages_start_late_and_match_hand_worked_values() -> None:
    held = prices(1, 2, 3, 4, 8)
    assert ind.sma(held, 3).isna().sum() == 2 and ind.sma(held, 3).iloc[-1] == 5
    # Seed (1+2+3)/3 = 2, then 2 + 0.5 x (4 - 2) = 3, then 3 + 0.5 x (8 - 3) = 5.5.
    assert ind.ema(held, 3).tolist()[2:] == [2, 3, 5.5]
    # Seed 2, then 2 + (4 - 2) / 3, then a third of the way to 8.
    assert ind.wilder(held, 3).tolist()[2:] == pytest.approx([2, 8 / 3, 8 / 3 + (8 - 8 / 3) / 3])
    assert ind.ema(prices(1, 2), 3).isna().all()


def test_atr_counts_gaps() -> None:
    bars = pd.DataFrame(
        {"high": [10, 15, 14], "low": [8, 13, 9], "close": [9, 14, 10]},
        index=pd.date_range("2026-01-01", periods=3), dtype=float,
    )  # fmt: skip
    assert ind.true_range(bars).tolist() == [2, 6, 5]
    assert ind.atr(bars, 2).tolist()[1:] == [4, 4.5]


def test_macd_and_bollinger_follow_their_definitions(walk: pd.DataFrame) -> None:
    close = walk["close"]
    made = ind.macd(close)
    assert made["macd"].first_valid_index() == close.index[25]
    assert made["signal"].first_valid_index() == close.index[33]
    line = ind.ema(close, 12) - ind.ema(close, 26)
    assert made["histogram"].iloc[-1] == pytest.approx((line - ind.ema(line, 9)).iloc[-1])
    band = ind.bollinger(close)
    last = close.iloc[-20:]
    assert band["upper"].iloc[-1] == pytest.approx(last.mean() + 2 * np.std(last))
    assert band["percent_b"].iloc[:19].isna().all()


def test_adx_is_high_in_a_trend_and_starts_after_two_periods(walk: pd.DataFrame) -> None:
    up = pd.DataFrame({"high": range(2, 62), "low": range(1, 61), "close": range(1, 61)},
                      index=pd.date_range("2026-01-01", periods=60), dtype=float)  # fmt: skip
    made = ind.adx(up)
    assert made["adx"].iloc[-1] == pytest.approx(100) and made["minus_di"].iloc[-1] == 0
    assert ind.adx(walk)["adx"].first_valid_index() == walk.index[27]
    assert ind.adx(walk)["adx"].dropna().between(0, 100).all()


def test_volume_indicators() -> None:
    bars = pd.DataFrame(
        {"high": [10, 12, 12], "low": [10, 12, 12], "close": [10, 12, 12],
         "volume": [100, 300, 50]}, index=pd.date_range("2026-01-01", periods=3), dtype=float,
    )  # fmt: skip
    assert ind.obv(bars).tolist() == [0, 300, 300]
    assert ind.vwap(bars).iloc[1] == pytest.approx((10 * 100 + 12 * 300) / 400)
    assert ind.vwap(bars, 2).isna().tolist() == [True, False, False]
    assert ind.volume_ratio(bars, 2).iloc[-1] == 50 / 200


def test_strength_pivots_turns_and_the_year_range(walk: pd.DataFrame) -> None:
    assert ind.relative_strength(prices(100, 120), prices(100, 110), 1).iloc[-1] == pytest.approx(
        1.2 / 1.1 - 1
    )
    levels = ind.floor_pivots(110, 100, 105)
    assert (levels["pivot"], levels["r1"], levels["s2"]) == (105, 110, 95)
    bars = pd.DataFrame({"high": [1, 2, 5, 3, 2, 1], "low": [1, 1, 1, 1, 1, 1]},
                        index=pd.date_range("2026-01-01", periods=6))  # fmt: skip
    turns = ind.swings(bars, 2)
    # The high of 5 on the third day is known on the fifth.
    assert turns["high"].tolist()[4] == 5 and turns["high"].notna().sum() == 1
    year = ind.year_range(walk)
    known = year["high"].dropna()
    assert known.index[0] >= walk.index[0] + pd.DateOffset(years=1)
    assert year["below_high"].dropna().le(0).all()


ALL = {
    "sma": lambda b: ind.sma(b["close"], 20), "ema": lambda b: ind.ema(b["close"], 20),
    "rsi": lambda b: ind.rsi(b["close"]), "atr": ind.atr,
    "macd": lambda b: ind.macd(b["close"]), "bollinger": lambda b: ind.bollinger(b["close"]),
    "adx": ind.adx, "obv": ind.obv, "vwap": ind.vwap, "swings": ind.swings,
    "year": ind.year_range, "volume": ind.volume_ratio,
    "strength": lambda b: ind.relative_strength(b["close"], b["open"], 20),
}  # fmt: skip


@pytest.mark.parametrize("name", ALL)
def test_no_indicator_sees_the_future(name: str, walk: pd.DataFrame) -> None:
    planted = walk.copy()
    planted.iloc[450:] *= 50
    now, later = ALL[name](walk.iloc[:450]), ALL[name](planted).iloc[:450]
    (pd.testing.assert_frame_equal if now.ndim == 2 else pd.testing.assert_series_equal)(now, later)
