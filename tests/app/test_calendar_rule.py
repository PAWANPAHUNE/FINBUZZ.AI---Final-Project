"""Finbuzz does not take Indian trading days from a package that misses holidays.

Two places ask it for New York only: the early closes of an American session, and the names that
the days get while an original script runs (it counts them with that calendar).
"""

from __future__ import annotations

import re

from .test_foundation import SRC

NEW_YORK_ONLY = {"services/charts/hours.py", "services/screens/original.py"}


def test_no_code_of_ours_uses_the_package_calendar_for_india() -> None:
    names = ("pandas_market_calendars", "exchange_calendars")
    held = {p.relative_to(SRC).as_posix(): p.read_text("utf-8") for p in SRC.rglob("*.py")}
    users = {name for name, text in held.items() if any(n in text for n in names)}
    assert users == NEW_YORK_ONLY
    for name in users:
        assert set(re.findall(r"get_calendar\(([^)]*)\)", held[name])) == {'"NYSE"'}
