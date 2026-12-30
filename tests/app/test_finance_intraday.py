"""The intraday breakout rules give what the original gives on the same American prices."""

from __future__ import annotations

import importlib.util
import json
import random
import sys
from collections import Counter
from datetime import date
from types import SimpleNamespace

import pytest

from finbuzz.finance import intraday
from finbuzz.finance.intraday import Levels
from finbuzz.upstream import source

FOLDER = source.HOME / "skills/vcp-intraday-entry/scripts"
pytestmark = pytest.mark.skipif(not FOLDER.is_dir(), reason="the original skills are not here")
DAY = date(2025, 12, 16)


@pytest.fixture(scope="module")
def original():
    sys.path.insert(0, str(FOLDER))
    try:
        spec = importlib.util.spec_from_file_location(
            "entry", FOLDER / "check_vcp_intraday_entry.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        yield module
    finally:
        sys.path.remove(str(FOLDER))


def day_of_prices(chance: random.Random, today: list) -> list[dict]:
    """A path that starts below 100 and often crosses it, with holes and stop touches now and
    then."""
    rows, last = [], 99.0
    for start in today:
        close = round(last + chance.gauss(0.03, 0.35), 2)
        high = round(max(last, close) + abs(chance.gauss(0, 0.1)), 2)
        low = round(min(last, close) - abs(chance.gauss(0, 0.1)), 2)
        if chance.random() > 0.003:
            volume = chance.choice([500, 900, 1500, 1501, 4000])
            rows.append({"start": start.isoformat(), "open": last, "high": high, "low": low,
                         "close": close, "volume": volume})  # fmt: skip
        last = close
    return rows


@pytest.mark.parametrize("past", [False, True])
def test_200_random_days_give_the_verdict_of_the_original(original, past) -> None:
    today = original.session_grid(DAY)
    before = original.previous_session_date(DAY)
    references = original.reference_grids(before)
    chance, seen = random.Random(7), Counter()
    levels = Levels(100.0, 96.5, 102.0)
    usual = [{"start": t.isoformat(), "open": 99, "high": 99, "low": 99, "close": 99,
              "volume": 1000} for ref in references for t in ref]  # fmt: skip
    for _ in range(200):
        rows = usual + day_of_prices(chance, today)
        if chance.random() < 0.05:
            rows.pop(chance.randrange(len(usual)))
        now = today[chance.randrange(1, len(today))] + intraday.STEP * chance.choice([0, 1, 20])
        same_slot = past and chance.random() < 0.5
        packet = {
            "schema_version": "1.0", "symbol": "MADE", "session": DAY.isoformat(),
            "source": "made up", "pivot": 100, "stop": 96.5, "max_entry": 102, "bars": rows,
            "as_of": now.isoformat(), "frozen_at": f"{before}T22:00:00Z",
        }  # fmt: skip
        theirs = original.evaluate(
            json.loads(json.dumps(packet)), "replay" if past else "signal", 5,
            "same_slot" if same_slot else "strict",
        )  # fmt: skip
        bars = {original.timestamp(r["start"], ""): SimpleNamespace(**r) for r in rows}
        ours = intraday.judge(today, bars, references, levels, now, past=past, same_slot=same_slot)
        assert (ours.status, ours.reason) == (theirs["status"], theirs["reason"])
        assert ours.volume == theirs.get("rvol")
        assert ours.paid == theirs.get("modeled_fill")
        if "signal_start" in theirs:
            assert ours.signal.isoformat() == theirs["signal_start"]
        seen[ours.status] += 1
    # Every branch that random prices can reach was compared.
    assert len(seen) >= 5, seen


@pytest.mark.parametrize(
    ("levels", "word"),
    [(Levels(100, 101, 102), "below the pivot"), (Levels(100, 95, 100), "above it"),
     (Levels(100, 90, 102), "8%"), (Levels(100, 97, 102), "")],
)  # fmt: skip
def test_levels_that_make_no_sense(levels, word) -> None:
    assert word in intraday.unusable(levels) and bool(word) == bool(intraday.unusable(levels))
