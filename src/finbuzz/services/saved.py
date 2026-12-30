"""Files of futures and options that somebody saved some time ago, and when one is too old.

A lot size, a list of last days and a price are true on the day of the file. The exchange changes
lots about twice a year, and says so only in newer files.
"""

from __future__ import annotations

from datetime import date
from typing import NamedTuple

from pydantic import Field

from finbuzz.data.contracts import Chain, DataGap, Rule
from finbuzz.services.kit import Context

MOST_DAYS = 45
RECENT = 5
"""Up to so many days the note is enough. An older day stands in the first line."""
LOTS = {"NIFTY50": "lot.nifty50", "NIFTYBANK": "lot.niftybank", "NIFTYFINSERV":
        "lot.niftyfinserv", "NIFTYMIDSELECT": "lot.niftymidselect",
        "NIFTYNEXT50": "lot.niftynext50"}  # fmt: skip
YES = "tick 'Old file' to use it all the same"
OLD_FILE = Field(
    False, description="Tick it to use a saved file of futures and options that is older than "
    f"{MOST_DAYS} days or holds only contracts that have ended"
)  # fmt: skip


class Lot(NamedTuple):
    units: int
    file: date | None = None
    """The day of the file it is from. None: it is from the rule book."""
    note: str = ""


def why_too_old(chain: Chain, today: date) -> str:
    """Why this file is not used without a yes, or nothing."""
    if (days := (today - chain.day).days) > MOST_DAYS:
        return f"it is {days} days old"
    if chain.contracts and chain.expiries[-1] < today:
        return "all contracts in it have ended"
    return ""


def lot(
    ctx: Context, symbol: str, chain: Chain | None, expiry: date | None, today: date, *,
    yes: bool = False,
) -> Lot | None:  # fmt: skip
    """From the file, unless the rule book knows a newer one. None: nobody knows it."""
    rule = _rule(ctx, symbol, today)
    newer = bool(rule and chain and rule.start and rule.start > chain.day)
    if chain and not newer and (yes or not why_too_old(chain, today)):
        held = _in_file(chain, expiry, today)
        if len(held) == 1:
            return Lot(held.pop(), chain.day)
    if rule is None:
        return None
    since = f", in force since {rule.start:%d %b %Y}" if rule.start else ""
    sure = "" if rule.verified else " It is from notices of brokers and not verified: compare it "\
        "with your broker's app."  # fmt: skip
    return Lot(int(rule.value), None, f"The lot of {int(rule.value)} is from the rule book{since}."
               + sure)  # fmt: skip


def _in_file(chain: Chain, expiry: date | None, today: date) -> set[int]:
    if expiry:
        return {c.lot_size for c in chain.contracts if c.lot_size and c.expiry == expiry}
    alive = [c for c in chain.contracts if c.expiry >= today] or chain.contracts
    return {c.lot_size for c in alive if c.lot_size}


def _rule(ctx: Context, symbol: str, today: date) -> Rule | None:
    if symbol not in LOTS:
        return None
    try:
        return ctx.data.rule(LOTS[symbol], today)
    except DataGap:
        return None
