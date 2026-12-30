# ruff: noqa: F811
"""Blind practice on kept contractions, scored by the original on prices worked out by hand."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from datetime import date, datetime

import pytest
from psycopg.types.json import Jsonb

from finbuzz import sandbox
from finbuzz.data.contracts import Bar
from finbuzz.services import saving
from finbuzz.services.screens import practice, setups
from finbuzz.upstream import source

from .conftest import member
from .fake_data import FakeData, weekdays
from .memory_help import home  # noqa: F401
from .research_help import do, rows, world  # noqa: F401
from .service_help import run_capability

pytestmark = [
    pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox"),
    pytest.mark.skipif(not source.HOME.is_dir(), reason="the original skills are not here"),
]
DAYS = weekdays(date(2025, 8, 1), 100)
SETUP = DAYS[-6]
FITS = {
    "sector": "", "price": 100.0, "composite_score": 82.5, "rating": "Strong VCP",
    "quality_rating": "Strong VCP", "valid_vcp": True, "execution_state": "Pre-breakout",
    "pattern_type": "Textbook VCP", "wide_and_loose": False, "distance_from_pivot_pct": -2.0,
    "sma200_distance_pct": 20.0, "entry_ready": True, "pivot_price": 102.0,
    "num_contractions": 3, "contractions": [], "stop_loss_price": 94.0, "risk_pct": 6.0,
    "dry_up_ratio": 0.6, "rs_rank_estimate": 88, "trend_template_score": 100.0,
}  # fmt: skip
UP = [102, 103, 104, 106, 107]
DOWN = [99, 97, 95, 93, 92]


def path(after: list[float]) -> list[Bar]:
    closes = [100.0] * (len(DAYS) - 5) + [float(c) for c in after]
    return [Bar(day=d, open=c, high=c + 0.5, low=c - 0.5, close=c, volume=100_000)
            for d, c in zip(DAYS, closes, strict=True)]  # fmt: skip


@pytest.fixture
def market() -> FakeData:
    fake = FakeData(today=date(2026, 1, 25))
    fake.bars_of("UPCO", path(UP))
    fake.bars_of("DOWNCO", path(DOWN))
    return fake


@pytest.fixture
def put(db, founder, market):
    """Two setups as `keep_setups` saves them. The first fits the rule, the second does not."""

    def add(symbol: str, decision: str, **facts) -> None:
        kept_at = datetime(SETUP.year, SETUP.month, SETUP.day, 18, tzinfo=saving.ZONES["IN"])
        with db.space(founder.tenant_id) as conn:
            conn.execute(
                "INSERT INTO setups (tenant_id, pattern, symbol, market, setup_day, facts, "
                "sources, decision, why, market_allows, kept_at) "
                "VALUES (%s, 'contraction', %s, 'IN', %s, %s, %s, %s, 'first reason', true, %s)",
                (founder.tenant_id, symbol, SETUP, Jsonb({"symbol": symbol, **FITS, **facts}),
                 Jsonb([market.ref("bars").model_dump(mode="json")]), decision, kept_at),
            )  # fmt: skip

    return add


@pytest.fixture
def two(put):
    put("UPCO", "wait")
    put("DOWNCO", "enter", dry_up_ratio=1.4)


def answers(*said: str) -> dict:
    return {"answers": [{"case": n, "decision": d, "why": "seen again"}
                        for n, d in enumerate(said, 1)]}  # fmt: skip


def by_share(run: dict) -> dict:
    return {r[1]: r for r in rows(run, "Each case")}


def original():
    folder = source.HOME / "skills" / setups.SKILL / "scripts"
    sys.path.insert(0, str(folder))
    try:
        spec = importlib.util.spec_from_file_location("replay_original", folder / practice.SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(folder))
    return module


def test_the_rule_and_the_kept_figures_are_those_of_the_original():
    held = original()
    assert held.RULES == {practice.RULE: practice.CHECKLIST}
    assert held.DEFAULT_HORIZON_DAYS == practice.DAYS
    assert practice.RALLY == held.RALLY_THRESHOLD_PCT
    result = {
        "symbol": "UPCO", "price": 100.0, "rating": "Good VCP", "valid_vcp": True,
        "vcp_pattern": {"pivot_price": 102, "num_contractions": 1, "extra": 1, "contractions": [
            {"label": "T1", "high_date": "2025-10-01", "high_price": 110, "low_date": "2025-10-09",
             "low_price": 95, "depth_pct": 13.6, "extra": 1}]},
        "pivot_proximity": {"stop_loss_price": 94, "risk_pct": 6},
        "volume_pattern": {"dry_up_ratio": 0.6}, "relative_strength": {"rs_rank_estimate": 88},
        "trend_template": {"score": 100},
    }  # fmt: skip
    assert setups.seen(result) == held.vcp_snapshot(result)


def test_the_first_decision_and_the_later_price_are_not_shown_before_the_answer(do, market, two):
    run = do("screens.practice", {}, data=market)
    shown = json.dumps(run["result"]["payload"])
    assert len(rows(run, "What you knew that evening")) == 2
    for told in ("first reason", "entry_ready", DAYS[-5].isoformat()):
        assert told not in shown
    # A price stands alone; the same digits inside a random id are no price.
    prices = set(re.findall(r"(?<![\w.-])\d+(?:\.\d+)?(?![\w-])", shown))
    assert "100.0" in prices and not {"107", "107.0", "92.5"} & prices
    [one, two_] = run["result"]["payload"]["charts"]
    assert one["x"][-1] == two_["x"][-1] == SETUP.isoformat()


def test_the_score_by_hand(do, market, two):
    drawn = rows(do("screens.practice", {}, data=market), "What you knew that evening")
    now = ["enter" if r[1] == "UPCO" else "pass" for r in drawn]
    run = do("screens.practice_answer", answers(*now), data=market)
    up, down = by_share(run)["UPCO"], by_share(run)["DOWNCO"]
    # Every check fits UPCO, so the rule says enter. It went from 100 to 107.
    assert up[3:] == ["wait", "enter", "enter", 7.0, 7.5, 1.5, False, "yes"]
    # Volume did not dry up for DOWNCO. It fell to 92, and through the stop of 94.
    assert down[3:9] == ["enter", "pass", "wait or pass", -8.0, -0.5, -8.5]
    assert down[9:] == [True, "no"]
    held = run["result"]["payload"]
    assert held["data"]["followed"] == 2 and held["data"]["same"] == 0
    kinds = {r[0]: r[1:] for r in rows(run, "Rule and result")}
    assert kinds[practice.KINDS["followed_favorable"]] == [0, 2]
    assert kinds[practice.KINDS["deviated_adverse"]] == [2, 0]
    assert "volume dried up" in next(
        r[1] for r in rows(run, "Why the rule said so") if r[0] == down[0]
    )


def test_a_bonus_after_the_setup_changes_no_score(do, market, two):
    market.bonus("UPCO", DAYS[-3], 2)
    do("screens.practice", {}, data=market)
    run = do("screens.practice_answer", answers("wait", "wait"), data=market)
    assert by_share(run)["UPCO"][6:9] == [7.0, 7.5, 1.5]


def test_answers_cannot_be_changed_after_the_result(do, market, two):
    do("screens.practice", {}, data=market)
    first = do("screens.practice_answer", answers("wait", "enter"), data=market)
    again = do("screens.practice_answer", answers("enter", "wait"), data=market)
    assert again["result"]["payload"] is None and "answered already" in again["reason"]
    last = do("screens.practice_answer", {}, data=market)
    assert rows(last, "Each case") == rows(first, "Each case")


@pytest.mark.parametrize("said", [{}, answers("wait"), answers("wait", "wait", "wait")])
def test_every_case_needs_an_answer(do, market, two, said):
    do("screens.practice", {}, data=market)
    run = do("screens.practice_answer", said, data=market)
    assert run["result"]["payload"] is None and "each of the 2 cases" in run["reason"]


def test_an_open_practice_is_shown_again_until_it_is_answered_or_ended(do, market, two):
    first = do("screens.practice", {"cases": 1}, data=market)
    again = do("screens.practice", {"cases": 1}, data=market)
    title = "What you knew that evening"
    assert rows(first, title) == rows(again, title)
    do("screens.practice", {"give_up": "phone rang"}, data=market)
    assert do("screens.practice_answer", answers("wait"), data=market)["result"]["payload"] is None
    do("screens.practice", {}, data=market)
    told = do("screens.practice_answer", answers("wait", "wait"), data=market)
    facts = {f["label"]: f["value"] for f in told["result"]["payload"]["facts"]}
    assert facts["Practices ended without answers"] == 1


def test_a_case_is_not_drawn_twice_unless_asked(do, market, two):
    do("screens.practice", {}, data=market)
    do("screens.practice_answer", answers("wait", "wait"), data=market)
    run = do("screens.practice", {}, data=market)
    assert run["result"]["payload"] is None and "practised before" in run["reason"]
    run = do("screens.practice", {"again": True}, data=market)
    assert len(rows(run, "What you knew that evening")) == 2


def test_a_missing_price_is_named_in_the_first_line(do, market, two):
    market.bars_of("UPCO", [b for b in path(UP) if b.day != DAYS[-2]])
    do("screens.practice", {}, data=market)
    held = do("screens.practice_answer", answers("wait", "wait"), data=market)["result"]
    assert held["status"] == "partial" and "not known" in held["payload"]["headline"]


def test_another_person_meets_none_of_it(do, db, settings, owner, market, two):
    do("screens.practice", {}, data=market)
    other = member(settings, owner, "other@example.com")
    for name, given in (("practice", {}), ("practice_answer", answers("wait", "wait"))):
        run = run_capability(db, other, f"screens.{name}", given, data=market)
        assert run["result"]["payload"] is None
