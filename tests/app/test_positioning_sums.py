"""Crowds, weekly turns and reactions to news, by hand and against the original scripts."""

from __future__ import annotations

import itertools
import random
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from finbuzz.finance import crowds, reaction
from finbuzz.finance.crowds import Week
from finbuzz.finance.reaction import Event

from .original_scripts import original

MONDAY = date(2025, 1, 6)
OLD_SIDE = {"long": "CROWDED_LONG", "short": "CROWDED_SHORT"}


def made(rows: list[tuple[float, float, float]], start: date = MONDAY) -> list[Week]:
    """Weeks from (high, low, close)."""
    return [Week(start + timedelta(7 * n), c, h, lo, c) for n, (h, lo, c) in enumerate(rows)]


def calm(count: int = 40) -> list[tuple[float, float, float]]:
    return [(101, 99, 100)] * count


def test_the_place_among_the_last_values_by_hand():
    assert crowds.place([10, 50, 30, 45], 4) == pytest.approx(87.5)
    assert crowds.place([500, 10, 50, 30], 3) == 50, "older values must not count"
    assert crowds.place([1, 2], 3) is None and crowds.place([4, 4, 4], 3) is None
    assert crowds.crowd(90) == "long" and crowds.crowd(10) == "short"
    assert crowds.crowd(89.9) is crowds.crowd(10.1) is None


def test_the_place_is_that_of_the_original():
    old, rng = original("cot-contrarian-detector", "cot_index"), random.Random(7)
    for _ in range(200):
        values = [rng.randint(-300, 300) for _ in range(rng.randint(5, 40))]
        assert crowds.place(values, 20) == old.compute_cot_index(values, 20)


def test_a_key_reversal_by_hand():
    """A new high at 105, and a close at 98 below the 99 of the week before."""
    found = crowds.turn(made([*calm(), (105, 97, 98)]), "long")
    assert (found.state, found.why) == ("yes", "key_reversal")
    assert dict(found.signs).keys() == {"key_reversal", "failed_extreme"}
    assert found.sure == "high", "two signs of a different kind"
    assert found.stop == 105 and not found.pivot


def test_no_sign_means_no():
    assert crowds.turn(made(calm()), "long").why == "no_turn"
    short = crowds.turn(made(calm(20)), "long")
    assert (short.state, short.why, short.stop) == ("unknown", "too_few_weeks", None)


def test_a_new_highest_close_after_the_sign_takes_it_back():
    rows = [*calm(), (105, 97, 98), (107, 98, 106)]
    assert crowds.turn(made(rows), "long").why == "crowd_goes_on"


def test_a_breakout_that_fails_within_three_weeks():
    rows = [*calm(), (104, 100, 103), (104, 101, 102), (102, 99.5, 100.5)]
    found = crowds.turn(made(rows), "long")
    assert dict(found.signs) == {"failed_breakout": MONDAY + timedelta(7 * 42)}
    late = [*calm(), (104, 100, 103), *[(104, 101, 102)] * 3, (102, 99.5, 100.5)]
    assert "failed_breakout" not in dict(crowds.turn(made(late), "long").signs)


def test_a_crowd_that_is_short_is_the_mirror():
    up = [*calm(), (105, 97, 98)]
    down = [(200 - lo, 200 - h, 200 - c) for h, lo, c in up]
    long, short = crowds.turn(made(up), "long"), crowds.turn(made(down), "short")
    assert (long.state, long.why, long.signs) == (short.state, short.why, short.signs)
    assert short.stop == 200 - long.stop == 95


def test_the_running_week_never_counts():
    days = [SimpleNamespace(day=MONDAY + timedelta(n), open=n, high=n, low=n, close=n)
            for n in range(12)]  # fmt: skip
    assert len(crowds.weeks(days, MONDAY + timedelta(11))) == 1, "the second week is running"
    held = crowds.weeks(days, MONDAY + timedelta(14))
    assert [(w.open, w.high, w.close) for w in held] == [(0, 6, 6), (7, 11, 11)]
    assert crowds.weeks(days, MONDAY + timedelta(3)) == [], "later days are not known yet"


def _walk(rng: random.Random, days: int) -> list[SimpleNamespace]:
    price, bars = 100.0, []
    for n in range(days):
        day = MONDAY + timedelta(n)
        if day.weekday() > 4 or rng.random() < 0.02:
            continue
        opened = price * (1 + rng.gauss(0, 0.006))
        price = opened * (1 + rng.gauss(0, 0.012))
        high = max(opened, price) * (1 + abs(rng.gauss(0, 0.006)))
        low = min(opened, price) * (1 - abs(rng.gauss(0, 0.006)))
        bars.append(SimpleNamespace(day=day, open=opened, high=high, low=low, close=price))
    return bars


def test_a_high_that_the_price_has_passed_is_no_stop():
    """60 weeks rising by 1, one spike of 137 half a year ago, then a high of 164 and a close of
    156. The original names 137, far below the price."""

    def week(n, high, close):
        start = date(2025, 1, 6) + timedelta(7 * n)
        return crowds.Week(start, 100 + n, high, 99 + n, close)

    held = [week(n, 137 if n == 32 else 101 + n, 100.5 + n) for n in range(60)]
    held.append(week(60, 164, 156))
    found = crowds.turn(held, "long")
    assert (found.state, found.stop, found.pivot) == ("yes", 164, False)


def test_the_weekly_chart_reads_like_the_original():
    """300 made-up price paths, both sides of the crowd: the same answer in every part."""
    old, rng, seen = original("technical-analyst", "weekly_price_action"), random.Random(11), set()
    stops: set[bool] = set()
    states = {"CONFIRMED": "yes", "NOT_CONFIRMED": "no", "INSUFFICIENT_DATA": "unknown"}
    reasons = {"continuation_intact": "crowd_goes_on", "no_reversal_evidence": "no_turn",
               "insufficient_weekly_bars": "too_few_weeks"}  # fmt: skip
    for _ in range(300):
        bars = _walk(rng, rng.randint(180, 700))
        today = bars[-1].day + timedelta(rng.randint(0, 4))
        rows = [{"date": b.day.isoformat(), "open": b.open, "high": b.high, "low": b.low,
                 "close": b.close, "volume": 1} for b in bars]  # fmt: skip
        for side in ("long", "short"):
            theirs = old.run_weekly_price_action(rows, OLD_SIDE[side], today.isoformat())
            ours = crowds.turn(crowds.weeks(bars, today), side)
            seen.add(ours.why)
            assert ours.state == states[theirs["verdict"]]
            assert ours.why == reasons.get(theirs["verdict_reason"], theirs["verdict_reason"])
            assert ours.sure == theirs["confidence"].lower()
            assert ours.used == theirs["weekly_bars_used"]
            levels = theirs["swing_levels"]
            if levels:
                named = levels["nearest_swing_high" if side == "long" else "nearest_swing_low"]
                # The original also takes a high that the price has passed since. Finbuzz does not.
                full = crowds.weeks(bars, today)
                since = [w for w in full if w.start.isoformat() >= named["week_of"]]
                passed = (max(w.high for w in since) > levels["stop_reference"] if side == "long"
                          else min(w.low for w in since) < levels["stop_reference"])  # fmt: skip
                stops.add(passed)
                if not passed:
                    assert ours.stop == levels["stop_reference"]
                    assert (ours.stop_week.isoformat(), ours.pivot) == (
                        named["week_of"], not named["fallback"])  # fmt: skip
                ours_beyond = ours.stop - full[-1].close
                assert ours_beyond >= 0 if side == "long" else ours_beyond <= 0
                assert {n: d.isoformat() for n, d in ours.signs} == {
                    short: theirs["checks"][long]["week_of"]
                    for long, short in old.CHECK_REASON_MAP.items()
                    if theirs["checks"][long]["triggered"]
                }
    assert stops == {True, False}
    assert len(seen) == 6, f"the paths did not reach every answer: {seen}"


def test_a_reaction_by_hand():
    """Every day +1% and -1% in turn; the three days of the news fall 3%."""
    closes = [100.0]
    for n in range(40):
        closes.append(closes[-1] * (1.01 if n % 2 else 0.99))
    at = len(closes)
    closes += [closes[-1] * 0.99, closes[-1] * 0.98, closes[-1] * 0.97]
    # Spread of 40 changes of 1% around zero: 1% x root(40 / 39) = 1.0127%. Times root 3: 1.7541%.
    assert reaction.usual_move(closes, at) == pytest.approx(0.010127, rel=1e-4)
    assert reaction.moved(closes, at, "long") == pytest.approx(-0.03 / 0.017541, rel=1e-4)
    assert reaction.moved(closes, at, "short") == pytest.approx(0.03 / 0.017541, rel=1e-4)
    assert reaction.moved(closes, at + 1, "long") is None, "the third day is not there yet"
    assert reaction.usual_move(closes, 20) is None, "too few days before it"


def test_news_on_touching_days_counts_once():
    held = [Event("a", 10, -1), Event("b", 12, 5), Event("c", 14, 5), Event("d", 17, -2)]
    groups = reaction.separate(held)
    assert [[e.name for e in g] for g in groups] == [["a", "b", "c"], ["d"]]
    found = reaction.judge(held, least=2)
    assert found.groups == 2
    assert found.drift == pytest.approx(2**0.5 * -1.5), "the first of a group stands for it"


def test_no_reaction_is_no_proof():
    """Three news without any move: a naive count would call that a failure."""
    still = [Event(str(n), 10 * n, 0.0) for n in range(3)]
    assert reaction.judge(still).why == "mixed"
    assert reaction.judge(still[:2]).state == "unknown"


def test_the_reactions_are_those_of_the_original():
    old = original("news-reaction-failure-analyzer", "reaction_math")
    rng, seen = random.Random(3), set()
    states = {"CONFIRMED": "yes", "NOT_CONFIRMED": "no", "INSUFFICIENT_EVIDENCE": "unknown"}
    for _ in range(400):
        closes = [100.0]
        for _ in range(119):
            closes.append(closes[-1] * (1 + rng.gauss(0, 0.01)))
        series = [((MONDAY + timedelta(n)).isoformat(), c) for n, c in enumerate(closes)]
        side, push = rng.choice(["long", "short"]), rng.choice([-1.2, 0, 0.8])
        ours, theirs = [], []
        for n, at in enumerate(sorted(rng.sample(range(15, 118), rng.randint(1, 7)))):
            day = series[at][0]
            back = old.compute_returns(series, day)["return_3d"]
            z = old.compute_zscore_3d(back, old.compute_daily_stdev(series, day))
            old_move = old.direction_adjusted_zscore(z, OLD_SIDE[side])
            move = reaction.moved(closes, at, side)
            assert move == pytest.approx(old_move) if old_move is not None else move is None
            if move is None:
                continue
            ours.append(Event(str(n), at, move + push))
            theirs.append(
                {"event_id": str(n), "effective_date": day, "effective_date_index": at,
                 "zscore_3d_adjusted": move + push}
            )  # fmt: skip
        found, was = reaction.judge(ours), old.synthesize_result(theirs, OLD_SIDE[side])
        seen.add((found.state, found.sure))
        assert found.state == states[was["verdict"]] and found.groups == was["n"]
        assert found.sure == was["confidence"].lower()
        if found.state != "unknown":
            assert found.drift == pytest.approx(was["drift_stat"])
            assert found.paid == was["responded_ratio"]
    assert seen >= {("yes", "high"), ("yes", "medium"), ("no", "medium"), ("unknown", "medium")}


def test_the_three_checks_count_in_the_order_of_the_original():
    gate = original("contrarian-setup-gate", "gate_logic")
    states = {"yes": gate.STATE_CONFIRMED, "no": gate.STATE_NOT_CONFIRMED,
              "unknown": gate.STATE_INSUFFICIENT, "open": gate.STATE_PENDING}  # fmt: skip
    words = {"READY_FOR_PLAN": "ready", "WATCHING_PRICE": "wait_for_price", "CROWDED": "crowded",
             "REJECTED": "rejected", "INSUFFICIENT_EVIDENCE": "not_enough"}  # fmt: skip
    seen = set()
    for crowded, news, price in itertools.product(("yes", "no", "unknown"), states, states):
        given = [gate.NormalizedInput(kind=k, state=states[s], reason="why")
                 for k, s in (("a", crowded), ("b", news), ("c", price))]  # fmt: skip
        verdict, _ = crowds.decide(crowded, news, price)
        seen.add(verdict)
        assert verdict == words[gate.decide_setup_status(*given)[0]], (crowded, news, price)
    assert len(seen) == 5
