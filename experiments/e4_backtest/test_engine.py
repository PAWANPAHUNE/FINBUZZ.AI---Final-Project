import random

import pytest
from engine import Bar, run

BARS = [Bar(100, 102), Bar(103, 105), Bar(104, 101), Bar(100, 99), Bar(98, 103)]


def test_signal_on_bar_close_fills_at_next_open():
    result = run(BARS, [10, 10, 0, 0, 0], cash=10_000, fee_rate=0)

    assert [(f.bar, f.shares, f.price) for f in result.fills] == [(1, 10, 103), (3, -10, 100)]


def test_hand_computed_equity_with_fees():
    # Buy 10 at 103 (fee 1.03); mark at 105, 101; sell 10 at 100 (fee 1.00).
    result = run(BARS, [10, 10, 0, 0, 0], cash=10_000, fee_rate=0.001)

    assert result.equity == pytest.approx(
        (10_000, 10_000 - 1030 - 1.03 + 1050, 10_000 - 1030 - 1.03 + 1010,
         10_000 - 1030 - 1.03 + 1000 - 1.0, 10_000 - 1030 - 1.03 + 1000 - 1.0)
    )


def test_changing_future_bars_never_changes_earlier_equity():
    rng = random.Random(7)
    bars = [Bar(o := 100 + rng.uniform(-3, 3), o + rng.uniform(-2, 2)) for _ in range(60)]
    target = [rng.choice([0, 5, 10]) for _ in bars]
    base = run(bars, target, 50_000, 0.001)

    cut = 30
    altered = bars[:cut] + [Bar(b.open * 3, b.close * 0.2) for b in bars[cut:]]
    other = run(altered, target, 50_000, 0.001)

    assert other.equity[:cut] == base.equity[:cut]


def test_no_trade_when_target_is_unchanged():
    assert run(BARS, [0] * 5, 1_000, 0.01).fills == ()


def test_matches_independent_return_sum_on_random_paths():
    # Oracle: total equity change = sum over bars of
    #   shares_held * (open_t - close_{t-1}) + new_target * (close_t - open_t) - fee
    for seed in range(20):
        rng = random.Random(seed)
        bars = [Bar(o := 100 + rng.uniform(-5, 5), o + rng.uniform(-3, 3)) for _ in range(80)]
        target = [rng.choice([0, 3, 7, -4]) for _ in bars]
        fee_rate = 0.0005
        result = run(bars, target, 100_000, fee_rate)

        total, held = 0.0, 0
        for t in range(1, len(bars)):
            new = target[t - 1]
            fee = abs(new - held) * bars[t].open * fee_rate
            total += held * (bars[t].open - bars[t - 1].close)
            total += new * (bars[t].close - bars[t].open) - fee
            held = new

        assert result.equity[-1] - result.equity[0] == pytest.approx(total, abs=1e-6)


def test_rejects_mismatched_lengths():
    with pytest.raises(ValueError):
        run(BARS, [1, 2], 1_000, 0)
