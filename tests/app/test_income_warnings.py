"""The six warnings against the original script, on many made-up cases."""

from __future__ import annotations

import importlib.util
import random
import sys
from pathlib import Path

import pytest

from finbuzz.services.income.warnings import FINE, LOOK, OPEN, WATCH, Known, check, worst

SCRIPT = Path(__file__).parents[2].joinpath(
    "upstream/claude-trading-skills/skills/kanchi-dividend-review-monitor/scripts"
    "/build_review_queue.py"
)  # fmt: skip
NAMES = {"cut": "T1", "cover": "T2", "debt": "T3", "news": "T4", "business": "T5", "policy": "T6"}
SAME = {LOOK: "REVIEW", WATCH: "WARN"}


def original():
    spec = importlib.util.spec_from_file_location("upstream_review", SCRIPT)
    made = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = made
    spec.loader.exec_module(made)
    return made


def draw(chance: random.Random) -> Known:
    paid = chance.choice([50, 80, 100])
    frees = [chance.choice([40, 60, 85, 95, 120, 400]) for _ in range(3)]
    return Known(
        latest=chance.choice([9, 9.95, 10, 11]), before=10, covers=tuple(paid / f for f in frees),
        free=frees[-1], paid_out=paid,
        net_debt=tuple(chance.sample([10, 20, 30, 40], 3)),
        interest_cover=tuple(chance.choice([1.5, 2.4, 3, 6]) for _ in range(2)),
        texts=(chance.choice(["Restatement of accounts", "Opens a new plant", "sales up"]),),
        revenue_growth=chance.choice([-2, 3]), margin_down=chance.random() < 0.5,
        guidance_down=chance.random() < 0.5, stalled=chance.random() < 0.5,
        was_cut=chance.random() < 0.2, swings=chance.random() < 0.2,
        frozen=chance.random() < 0.3, special=chance.random() < 0.3,
    )  # fmt: skip


def as_theirs(k: Known) -> dict:
    return {
        "ticker": "X", "instrument_type": "stock",
        "dividend": {
            "latest_regular": k.latest, "prior_regular": k.before,
            "flags": {"cut_flag": k.was_cut, "variable_policy_flag": k.swings,
                      "freeze_flag": k.frozen, "special_dividend_flag": k.special},
        },
        "cashflow": {"fcf": k.free, "dividends_paid": k.paid_out,
                     "coverage_ratio_history": list(k.covers)},
        "balance_sheet": {"net_debt_history": list(k.net_debt),
                          "interest_coverage_history": list(k.interest_cover)},
        "capital_returns": {}, "filings": {"headlines": list(k.texts)},
        "operations": {"revenue_cagr_5y": k.revenue_growth,
                       "margin_trend": "down" if k.margin_down else "up",
                       "guidance_trend": "down" if k.guidance_down else "up",
                       "dividend_growth_stalled": k.stalled},
    }  # fmt: skip


@pytest.mark.skipif(not SCRIPT.exists(), reason="the upstream copy is not here")
def test_the_same_warnings_as_the_original():
    theirs, chance, seen = original(), random.Random(7), set()
    for _ in range(3000):
        known = draw(chance)
        if known.covers[-1] > 1 >= known.covers[-2]:
            # The original takes the newest year for two years when it is in the history too.
            assert check(known)[1].state == WATCH
            continue
        ours = {NAMES[f.rule]: SAME[f.state] for f in check(known) if f.state in SAME}
        report = theirs.evaluate_holding(as_theirs(known))
        assert ours == {f["trigger"]: f["status"] for f in report["findings"]}, known
        assert SAME.get(worst(check(known)), "OK") == report["status"]
        seen |= set(ours.items())
    # Every warning there is. T1 and T4 have no milder form.
    assert len(seen) == 10


def test_nothing_known_is_not_fine():
    states = {f.rule: f.state for f in check(Known())}
    assert set(states.values()) == {OPEN}


def test_a_bank_is_not_judged_by_cash_and_debt():
    bank = Known(latest=2, before=2, no_balance="a bank", free=-5, paid_out=5)
    states = {f.rule: f.state for f in check(bank)}
    assert states["cover"] == states["debt"] == OPEN and states["cut"] == FINE


def test_a_payment_that_is_late_is_not_called_a_cut():
    (first, *_) = check(Known(latest=10, before=10, late=True))
    assert first.state == LOOK and "Look it up" in first.why
