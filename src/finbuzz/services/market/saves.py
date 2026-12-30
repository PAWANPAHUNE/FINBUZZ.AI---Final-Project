"""What to say when a figure of the exchange has not come yet."""

from __future__ import annotations

from finbuzz.data.dates import SAVE_IT
from finbuzz.data.order import COMES, NOW

POSITIONS = EVENTS = f"{COMES}. {NOW}"
MEMBERS = "Finbuzz fetches NSE's lists of members by itself once a week"


def exact(reason: str) -> str:
    """The reason of the data service, with the button that brings the file at once."""
    return reason.replace(SAVE_IT, f"{SAVE_IT}. {NOW}")
