"""Original scripts on the same made-up input, for comparison."""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest

from finbuzz import sandbox, upstream
from finbuzz.upstream import source

original = pytest.mark.skipif(
    not source.HOME.is_dir() or bool(sandbox.unavailable()),
    reason="the original skills or the closed box are not on this computer",
)


def report(done: upstream.Done, part: str = "") -> dict:
    """The JSON report a script wrote."""
    assert done.ok, (done.stdout[-1500:], done.stderr[-1500:])
    names = [n for n in done.files if n.endswith(".json") and part in n and "history" not in n]
    assert names, list(done.files)
    return json.loads(done.files[names[0]])


def sessions(count: int, last: date | None = None) -> list[date]:
    """New York trading days up to yesterday, oldest first, as the scripts check them."""
    import pandas_market_calendars as calendars

    last = last or date.today() - timedelta(1)
    held = calendars.get_calendar("NYSE").schedule(last - timedelta(count * 2 + 20), last)
    return [d.date() for d in held.index][-count:]
