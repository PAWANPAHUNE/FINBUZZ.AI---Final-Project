"""The day that an answer speaks of."""

from __future__ import annotations

from datetime import date, datetime

from finbuzz.services.saving import local_day


def stated(as_of: str | datetime) -> date:
    """A day without an hour is saved as midnight, UTC. Any other moment is on its day in India."""
    at = datetime.fromisoformat(str(as_of))
    midnight = (at.hour, at.minute, at.second, at.microsecond) == (0, 0, 0, 0)
    return at.date() if midnight else local_day("IN", at)
