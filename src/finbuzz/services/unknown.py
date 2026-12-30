"""What to do when nothing is found under a symbol."""

from __future__ import annotations

from finbuzz.data.contracts import DataGap

HINT = "Perhaps it has another symbol on the exchange: look it up with Find an instrument"


def pointed(gap: DataGap) -> DataGap:
    """The same gap with the next step. An old or a forbidden figure needs another step."""
    if gap.status != "missing" or HINT in gap.reason:
        return gap
    return DataGap(gap.reason_code, f"{gap.reason.rstrip('.')}. {HINT}", gap.status)
