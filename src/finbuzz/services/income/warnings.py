"""Six warnings on a dividend share that is held, by the rules of `kanchi-dividend-review-monitor`.

Each rule always gives a result. "not checked" is one of them and is never the same as "fine".
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise

LOOK, WATCH, OPEN, FINE = "look closer", "watch", "not checked", "fine"
ORDER = (LOOK, WATCH, OPEN, FINE)
WEAK_COVER = 2.5
STRETCH = 1.10
RED_FLAGS = (
    "item 4.02", "non-reliance", "restatement", "material weakness", "sec investigation",
    # Added for India.
    "auditor resign", "resignation of auditor", "forensic audit", "sebi order", "qualified opinion",
    "defaults on", "default on",
)  # fmt: skip
RULES = {
    "cut": "Dividend lower or missing",
    "cover": "Covered by free cash",
    "debt": "Debt and interest",
    "news": "Red flags in the news",
    "business": "Business shrinking",
    "policy": "Dividend policy",
}


@dataclass(frozen=True)
class Known:
    """What was found out. None or empty means that nobody could say."""

    latest: float | None = None
    before: float | None = None
    late: bool = False
    """The next payment is overdue by its own rhythm."""
    unclear: bool = False
    """Less than in the year before, but it may have been a special one, or more may come."""
    covers: tuple[float, ...] = ()
    """Dividends over free cash for each year, oldest first."""
    free: float | None = None
    paid_out: float | None = None
    net_debt: tuple[float, ...] = ()
    interest_cover: tuple[float, ...] = ()
    texts: tuple[str, ...] | None = None
    revenue_growth: float | None = None
    margin_down: bool | None = None
    guidance_down: bool | None = None
    stalled: bool | None = None
    was_cut: bool | None = None
    swings: bool | None = None
    frozen: bool | None = None
    lower: bool = False
    """The last whole year paid less, but no more than 5% less."""
    empty: str = ""
    """Whole years without a payment."""
    special: bool = False
    no_balance: str = ""
    """Why cover and debt mean nothing for it, such as a bank."""


@dataclass(frozen=True)
class Found:
    rule: str
    state: str
    why: str


def check(k: Known) -> list[Found]:
    return [_cut(k), _cover(k), _debt(k), _news(k), _business(k), _policy(k)]


def worst(found: Sequence[Found]) -> str:
    return min((f.state for f in found), key=ORDER.index)


def _cut(k: Known) -> Found:
    if k.late:
        return Found("cut", LOOK, "no dividend for longer than usual: it was not paid, or the data "
                     "misses it. Look it up before you call it a cut")  # fmt: skip
    if k.latest is None or k.before is None:
        return Found("cut", OPEN, "two dividends to compare are not known")
    if k.latest < k.before * 0.99:
        if k.unclear:
            return Found("cut", LOOK, "less in the last 12 months than in the 12 before: it was "
                         "cut, one was special, or more is still to come")  # fmt: skip
        return Found("cut", LOOK, "the last dividend is more than 1% lower than the one before")
    return Found("cut", FINE, "not lower than the one before")


def _cover(k: Known) -> Found:
    if k.no_balance:
        return Found("cover", OPEN, k.no_balance)
    if k.free is None or k.paid_out is None:
        return Found("cover", OPEN, "free cash or the dividends paid are not known")
    if k.free <= 0 < k.paid_out:
        return Found("cover", LOOK, "it paid dividends without any free cash")
    high = [c > 1 for c in k.covers[-2:]]
    if len(high) == 2 and all(high):
        return Found("cover", LOOK, "dividends were higher than free cash two years in a row")
    if high and high[-1]:
        return Found("cover", WATCH, "dividends were higher than free cash in the last year")
    if len(k.covers) >= 2 and k.covers[-1] > 0.8 and k.covers[-1] > k.covers[-2]:
        return Found("cover", WATCH, "dividends take more than 80% of free cash, and more than the "
                     "year before")  # fmt: skip
    return Found("cover", FINE, "free cash was higher than the dividends")


def _debt(k: Known) -> Found:
    if k.no_balance:
        return Found("debt", OPEN, k.no_balance)
    if len(k.net_debt) < 3 and not k.interest_cover:
        return Found("debt", OPEN, "debt of three years and interest are not known")
    rises = len(k.net_debt) >= 3 and all(a < b for a, b in pairwise(k.net_debt[-3:]))
    less = len(k.interest_cover) >= 2 and k.interest_cover[-1] < k.interest_cover[-2]
    weak = bool(k.interest_cover) and k.interest_cover[-1] < WEAK_COVER
    stretched = bool(k.free and k.free > 0 and (k.paid_out or 0) > k.free * STRETCH)
    if rises and (less or weak or stretched):
        return Found("debt", LOOK, "debt rose two years in a row while the cover of interest or "
                     "the free cash got weaker")  # fmt: skip
    if rises or (less and weak):
        why = "profit covers the interest less than 2.5 times, and less than before"
        return Found("debt", WATCH, "debt rose two years in a row" if rises else why)
    if len(k.net_debt) < 3 or not k.interest_cover:
        return Found("debt", OPEN, "debt of three years or the interest is not known")
    return Found("debt", FINE, "debt does not rise, or its interest is well covered")


def _news(k: Known) -> Found:
    if k.texts is None:
        return Found("news", OPEN, "no news could be read")
    text = " ".join(k.texts).lower()
    if hits := [w for w in RED_FLAGS if w in text]:
        return Found("news", LOOK, f"headlines name: {', '.join(hits)}")
    if not text:
        return Found("news", OPEN, "no headline was found, which proves nothing")
    return Found("news", FINE, "no red-flag word in the headlines that were found")


def _business(k: Known) -> Found:
    signs = {
        "revenue shrinks": None if k.revenue_growth is None else k.revenue_growth < 0,
        "the profit margin falls": k.margin_down, "the company expects less": k.guidance_down,
        "the dividend does not grow": k.stalled,
    }  # fmt: skip
    seen = [name for name, true in signs.items() if true]
    blind = [name for name, true in signs.items() if true is None and name != "the company expects "
             "less"]  # fmt: skip
    if len(seen) >= 3:
        return Found("business", LOOK, ", ".join(seen))
    if len(seen) == 2:
        return Found("business", WATCH, ", ".join(seen))
    if blind:
        return Found("business", OPEN, f"nobody could say whether {' or '.join(blind)}")
    return Found("business", FINE, f"only that {seen[0]}" if seen else "no sign of it")


def _policy(k: Known) -> Found:
    if k.was_cut:
        return Found("policy", LOOK, "the yearly dividend was cut by more than 5%")
    if k.swings:
        return Found("policy", LOOK, "the dividend follows the profit and swings, so it is no "
                     "steady income")  # fmt: skip
    if k.frozen:
        return Found("policy", WATCH, "the yearly dividend did not change")
    if k.special:
        return Found("policy", WATCH, "a special dividend makes the last yield look higher")
    if k.late:
        return Found("policy", OPEN, "nobody knows yet why the next dividend did not come")
    if k.empty:
        return Found("policy", OPEN, f"no dividend in {k.empty}: not paid, or the data misses it")
    if None in (k.was_cut, k.swings, k.frozen):
        return Found("policy", OPEN, "fewer than three whole years of dividends are known")
    if k.lower:
        return Found("policy", FINE, "a little lower than the year before; a cut is more than 5%")
    return Found("policy", FINE, "raised, not cut")
