"""Cycle phase, heat and age of a theme, and streaks of flows: by hand and against the original."""

from __future__ import annotations

import random

import pandas as pd
import pytest

from finbuzz import upstream
from finbuzz.finance import sectors, uptrend

from .market_help import original, report, sessions

SHARE = {"Technology": 0.40, "Consumer Cyclical": 0.35, "Industrials": 0.33, "Financial": 0.30,
         "Communication Services": 0.25, "Energy": 0.22, "Basic Materials": 0.20,
         "Real Estate": 0.15, "Healthcare": 0.12, "Consumer Defensive": 0.10,
         "Utilities": 0.05}  # fmt: skip


def held(share: dict[str, float], up: set[str]) -> pd.DataFrame:
    return pd.DataFrame({"ratio": share, "up": {n: n in up for n in share}})


def test_a_recovery_is_seen_by_who_leads_and_who_trails() -> None:
    found = sectors.phase(held(SHARE, set(list(SHARE)[:5])), sectors.US_PHASES)
    # Leaders all in the top five: 40. Laggards all in the bottom five: 30. Directions: 30.
    assert found.scores["early"] == 100
    assert found.name == "early"
    # The middle one, Energy, is in neither half.
    assert found.scores["mid"] == pytest.approx(3 / 4 * 40 + 30 + 5 / 6 * 30, abs=0.1)


def test_too_few_sectors_are_no_phase() -> None:
    assert sectors.phase(held({"Technology": 0.4, "Energy": 0.1}, set()), sectors.US_PHASES) is None


def csv(rows: pd.DataFrame, day: str) -> str:
    lines = ["Sector,Ratio,10MA,Trend,Slope,Status"]
    lines += [f"{n},{r.ratio},{r.ratio},{'Up' if r.up else 'Down'},{0.01 if r.up else -0.01},Normal"
              for n, r in rows.iterrows()]  # fmt: skip
    return "\n".join(lines) + "\n"


@original
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_groups_and_phase_equal_the_original(seed: int) -> None:
    chance = random.Random(seed)
    share = {n: round(chance.uniform(0.03, 0.5), 3) for n in SHARE}
    rows = held(share, {n for n in SHARE if chance.random() > 0.5})
    day = str(sessions(1)[-1])
    home = "https://raw.githubusercontent.com/tradermonty/uptrend-dashboard/main/data"
    done = upstream.run(
        "sector-analyst", "analyze_sector_rotation.py",
        ["--json", "--save", "--output-dir", "."],
        replies=[
            {"url": f"{home}/sector_summary.csv", "body": csv(rows, day)},
            {"url": f"{home}/uptrend_ratio_timeseries.csv", "body": f"date,ratio\n{day},0.3\n"},
        ],
    )  # fmt: skip
    theirs = report(done)
    part, warnings = uptrend.rotation(rows, uptrend.US_GROUPS)
    groups = next(v for k, v in theirs.items() if isinstance(v, dict) and "regime" in v)
    assert round(part.score) == pytest.approx(groups["score"], abs=1)
    assert ("late_cycle" in warnings) == groups["late_cycle_flag"]
    cycle = next(v for v in theirs.values() if isinstance(v, dict) and "phase" in v)
    ours = sectors.phase(rows, sectors.US_PHASES, middle_twice=True)
    assert ours.scores == pytest.approx(cycle["scores"], abs=0.1)
    assert ours.sureness == cycle["confidence"]


def test_heat_as_in_the_examples_of_the_original() -> None:
    assert sectors.strength(15) == pytest.approx(50)
    assert sectors.strength(-15) == pytest.approx(50)
    assert sectors.strength(30) == pytest.approx(79, abs=1)
    assert sectors.busy(1.2, 1.0) == pytest.approx(57.7, abs=0.1)
    assert sectors.busy(2.5, 1.0) == 100
    assert sectors.taking_part(0.7) == pytest.approx(32.8, abs=0.1)
    # 0.35 x 50 + 0.20 x 57.7 + 0.25 x 60 + 0.20 x 32.8
    parts = {"strength": 50, "busy": 57.7, "uptrend": 60, "taking_part": 32.8}
    assert sectors.heat(parts) == pytest.approx(50.6, abs=0.1)
    parts["busy"] = None
    assert sectors.heat(parts) == pytest.approx((17.5 + 15 + 6.56) / 0.8, abs=0.1)
    assert sectors.heat(dict.fromkeys(parts)) is None


def test_the_age_of_a_theme() -> None:
    moves = {"month": 5.0, "quarter": 12.0, "half": 30.0, "year": 1.0}
    assert sectors.lasting(moves, rising=True) == 75
    assert sectors.lasting({**moves, "month": None}, rising=True) == 50
    assert sectors.crowded(3, 10) == 60
    parts = {"lasting": 75, "hot": 60, "near_high": 100, "price": None, "funds": None}
    assert sectors.age(parts) == pytest.approx((75 + 60 + 100) / 3)
    assert sectors.stage(78.3) == "Mature"
    assert sectors.stage(80) == "Exhausting"


def test_flows_add_up_and_count_the_days_in_a_row() -> None:
    days = pd.bdate_range("2026-01-01", periods=30)
    net = pd.Series([100.0] * 25 + [-50, -50, -20, -30, -10], days)
    found = sectors.flow(net)
    assert (found.last, found.week, found.month) == (-10, -160, 1600 - 160)
    assert found.streak == -5
    # Of all that moved in 21 days, 1760, the net is 1440.
    assert found.lean == pytest.approx(1440 / 1760)
    assert sectors.flow(net.iloc[:3]).month is None
