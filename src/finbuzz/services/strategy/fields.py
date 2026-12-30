"""One figure of the form: is it in the person's words, and is it the figure of this field?

The same 10 can be a stop, a target, a risk, a number of shares or a number of days. The words
around it say which.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from decimal import Decimal

from finbuzz.services.strategy import meaning, proof
from finbuzz.services.strategy.found import PLACES, Found, quoted
from finbuzz.services.strategy.said import Kind, Said, clause_at
from finbuzz.services.strategy.words import Figure

_DOWN = re.compile(r"\b(down|falls?|fell|drops?|loss|lose|loses|stop|stop-?loss|t?sl|below|under|"
                   r"gir\w*|neeche|nuksan|minus)\b")  # fmt: skip
_UP = re.compile(
    r"\b(up|book|profits?|gains?|targets?|tgt|rises?|rose|above|upar|fayda|munafa|badh\w*|tp)\b"
)
_KINDS: dict[str, tuple[Kind, ...]] = {
    "after_days": ("days",), "at_least_days": ("days",), "stop_atr": ("plain",),
    "trail_atr": ("plain",), "positions": ("plain",), "amount": ("plain",),
    "fee_per_order": ("plain",), "slippage_percent": ("percent", "bps"),
}  # fmt: skip
_MONEY = r"fee|broker|charge|commission|cost|₹|\brs\b|rupee|\$|dollar|\border|\bpay|\btakes?\b"
_TRAIL = r"trail|\btsl\b|\bpeak|\btop\b|highest|\bhigh\b|unch|follow"
_SHORTEST = (
    r"at least|at the earliest|minimum|\bmin\b|(?:no|not) less than|kam se kam|for the first|"
    r"\b(?:no|not|don't|never|without|mat|nahi)\b.{0,30}\b(?:sell\w*|exit\w*|sale|bech\w*|"
    r"nik[al]\w*|before|pehle)\b|\b(?:sell|exit|bech\w*|nik[al]\w*) (?:mat|nahi)\b|"
    r"\bmat (?:bech|nikal)"
)
"""How a shortest time is said: "hold min 10 days", "10 din tak mat becho"."""
_NEEDS = {
    "stop_atr": r"\batr|range", "trail_percent": _TRAIL,
    "trail_atr": rf"(?=.*(?:\batr|range))(?=.*(?:{_TRAIL}))",
    "at_least_days": rf"{_SHORTEST}",
    "amount": _MONEY + r"|\beach|\bper\b|\bhar\b|\bpaisa|worth|\bwith\b|lakh|lac\b|thousand|\dk\b",
    "volatility_target_percent": r"volatil|\bvol\b",
    "slippage_percent": r"slip|worse", "most_of_volume_percent": r"volume|traded|turnover",
    "fee_per_order": _MONEY, "fee_percent": _MONEY,
}  # fmt: skip
"""What must be spoken of around the figure."""
_BETTER = {
    "risk_percent": r"risk|\blos[est]|jokhim|nuksan",
    "most_in_one_percent": r"most|max|never|not? more|limit|up to|exceed|under|below|zyada|\bcap",
}  # fmt: skip
"""The same, but a person can also mean it in other words."""
_AGAINST = {
    "weight_percent": r"\brisk|slippage|volume|brokerage|commission|\bfees?\b|profit|\bloss\b|"
                      r"\btarget|\bstop|\bat most\b|\bmax(?:imum)?\b|\bnot more than\b|\bup to\b|"
                      r"\bnever more\b|\blimit",
    "risk_percent": r"\bprofit|\btarget|slippage|volume|brokerage",
    "after_days": _SHORTEST,
    "stop_percent": r"\btrail|\btsl\b|"
                    r"from (?:its |the |their |his )?(?:\w+ )?(?:peak|top|highest|high)\b",
    "stop_atr": r"\btrail|\btsl\b",
    "amount": r"\b(?:capital|account|portfolio|total|corpus|fund size|in all|altogether|budget|"
              r"i have|i've|i got|mere paas|mera paisa|my money|start(?:ing)? with)\b"
              r"(?!.*\b(?:each|per|every|har)\b)",
    "positions": r"\b(?:shares?|stocks?|units?|qty|quantity) (?:(?:of|in|for) )?"
                 r"(?:each|every|apiece|per|one)\b",
}  # fmt: skip
"""Words that make another thing of the figure."""
_WHY_AGAINST = {
    "after_days": "these words name the shortest time, and here a share is sold on that day",
    "stop_percent": "this is a stop that follows the highest price, so it belongs in trail_percent",
    "stop_atr": "this is a stop that follows the highest price, so it belongs in trail_atr",
    "amount": "this is the money of the whole account and not of one purchase",
    "positions": "this is a number of shares to buy, and here the size is a part of the account",
}
_HARD_AGAINST = frozenset(_WHY_AGAINST)
LOWER = re.compile(r"whichever (?:is )?(?:the )?(?:lower|less|lowest|smaller|cheaper|kam)\b")


def look_at(found: Found, name: str, held: Figure) -> None:
    place = PLACES[name]
    if not (quote := quoted(found, place, held.words)):
        return
    kinds, value = _KINDS.get(name, ("percent",)), meaning.exact(held.value)
    said = found.figures(quote)
    fit = [s for s in said if s.kind in kinds and value == _as(name, s)]
    if (
        not fit
        and name in _BARE
        and (fit := [s for s in said if _is_bare_percent(found.whole, s) and s.value == value])
    ):
        found.tell(f"“{quote}” names no unit. It is read as {value.normalize():f}%.")
    if fit and name in _FROM_THE_PRICE_PAID and all(_FROM_ELSEWHERE.match(found.whole, s.at[1])
                                                    for s in fit):  # fmt: skip
        found.fault(f"{place}: “{clause_at(found.whole, fit[0].at[0])}” counts from another price, "
                    "and here it counts from the price paid. That cannot be said")  # fmt: skip
        return
    if fit and name == "amount" and all(_IS_A_PRICE.search(found.whole[: s.at[0]]) for s in fit):
        found.fault(f"{place}: in “{clause_at(found.whole, fit[0].at[0])}” this is a price of the "
                    "share and no sum for a purchase")  # fmt: skip
        return
    if fit and name == "positions" and (hit := _of_a_share(found, fit)):
        found.fault(f"{place}: “{hit}” is a number of shares to buy, and here the size is a part "
                    "of the account")  # fmt: skip
        return
    if fit and name == "amount" and all(_OF_SHARES.match(found.whole, s.at[1]) for s in fit):
        found.fault(f"{place}: “{quote}” is a number of shares and no sum of money")
        return
    if not fit:
        found.fault(_why_not(place, value, kinds, said, quote))
        return
    clauses = {s: clause_at(found.whole, s.at[0]) for s in fit}
    if name == "after_days" and not (fit := [s for s in fit if not _is_period(found.whole, s)]):
        found.fault(f"{place}: in “{quote}” this is the period of an average or a similar figure")
        return
    around = " ".join(
        [quote, *clauses.values(), *(_before_or(found.whole, c) for c in clauses.values())]
    )
    if (needs := _NEEDS.get(name)) and not re.search(needs, around):
        found.fault(f"{place}: the words “{quote}” do not speak of it")
        return
    if (needs := _BETTER.get(name)) and not re.search(needs, around):
        found.fault(f"{place}: the words “{clauses[fit[0]]}” do not speak of it", hard=False)
    if (other := _AGAINST.get(name)) and all(re.search(other, clauses[s]) for s in fit):
        why = _WHY_AGAINST.get(name, "these words seem to speak of something else")
        found.fault(f"{place}: “{clauses[fit[0]]}”: {why}", hard=name in _HARD_AGAINST)
    found.uses(fit[0], quote)
    if (not_for := _ROLES.get(name)) and all(proof.role_of(found.whole, s) in not_for for s in fit):
        found.fault(f"{place}: in “{clauses[fit[0]]}” the {value.normalize():f} is the "
                    f"{_ROLE_NAMES[proof.role_of(found.whole, fit[0])]}")  # fmt: skip
        return
    wrong, right = {"stop_percent": (_UP, _DOWN), "target_percent": (_DOWN, _UP)}.get(
        name, (None, None)
    )
    if right and not right.search(around):
        found.fault(f"{place}: no word in “{clauses[fit[0]]}” says so", hard=False)
    if wrong and all(wrong.search(c) and not right.search(c) for c in clauses.values()):
        found.fault(f"{place}: the words “{clauses[fit[0]]}” say the opposite")


_FROM_THE_PRICE_PAID = ("stop_percent", "target_percent")
_FROM_ELSEWHERE = re.compile(
    r"\s*(?:stop(?:[- ]?loss)? |sl )?(?:below|under|beneath|above|over|from|of|off|se|ke)?\s*"
    r"(?:the |its |their |that |a |an )*(?:\w+(?:'s)? |\d+[- ]?\w+ ){0,3}?"
    r"(?:lows?|open|average|[sed]?ma|swing|support|resistance|candle|bands?|previous close)\b"
)
""" "1% below yesterday's low" is no stop below the price paid."""
_IS_A_PRICE = re.compile(r"\b(?:prices?|priced|bhav|trad\w+|quot\w+|costs?|costing|close|above|"
                         r"below|under|over)\b[^,.;]{0,20}$")  # fmt: skip


def _of_a_share(found: Found, fit: list[Said]) -> str:
    """ "10 shares of Infosys" is a number to buy. "10 shares of the Nifty 50" is one to hold."""
    for s in fit:
        behind = re.match(r"\s*(?:shares?|stocks?|units?|qty|quantity) (?:of |in )?",
                          found.whole[s.at[1] :])  # fmt: skip
        after = found.whole[s.at[1] + behind.end() :] if behind else ""
        if hit := next((n for n in found.names if after.startswith(n)), ""):
            return f"{found.whole[slice(*s.at)]}{behind[0]}{hit}"
    return ""


_ROLES = {
    "stop_percent": ("target", "risk"), "trail_percent": ("target", "risk"),
    "target_percent": ("stop", "risk"), "risk_percent": ("stop", "target"),
    "weight_percent": ("stop", "target", "risk"),
}  # fmt: skip
_ROLE_NAMES = {"stop": "loss that sells", "target": "gain that sells", "risk": "risk of a trade"}
_BARE = ("stop_percent", "target_percent", "trail_percent")
_OF_SHARES = re.compile(r"\s*(?:shares?|stocks?|units?|qty|quantity)\b")
_MONEY_OR_POINTS = re.compile(r"\s*(?:points?|pts?|rs|rupees?|₹|\$|paise|x|times|r|atrs?|"
                              r"days?|din)\b")  # fmt: skip
_MOST_BARE = 50


def _is_bare_percent(whole: str, said: Said) -> bool:
    """ "Target 8 sl 4" means percent. "Target 1650" is a price, and "8 points" are none either."""
    before = whole[max(0, said.at[0] - 4) : said.at[0]]
    return (said.kind == "plain" and 0 < said.value <= _MOST_BARE
            and not _MONEY_OR_POINTS.match(whole, said.at[1])
            and not re.search(r"(?:₹|rs\.?|\$)\s*$", before))  # fmt: skip


def _before_or(whole: str, clause: str) -> str:
    """In "a fee of ₹20 or 0.03%" the second figure is a fee as well."""
    before = whole[: whole.find(clause)]
    found = re.search(r"\s(?:or|ya)\s$", before)
    return clause_at(whole, found.start() - 1) if found else ""


def _is_period(whole: str, said: Said) -> bool:
    behind = whole[said.at[1] :]
    return meaning.is_of_prices(whole, said) or bool(
        re.match(r"[- ]*(?:rsi|atr|return|range|volume|momentum)\b", behind)
    )


def unit(name: str) -> str:
    """What stands behind the figure of a field when it is shown."""
    kind = _KINDS.get(name, ("percent",))[0]
    return {"percent": "%", "days": " trading days"}.get(kind, " ATR" if "atr" in name else "")


def _as(name: str, said: Said) -> Decimal:
    """10 basis points are 0.1 percent."""
    return said.value / 100 if name == "slippage_percent" and said.kind == "bps" else said.value


def _why_not(
    place: str, value: Decimal, kinds: Iterable[Kind], said: list[Said], quote: str
) -> str:
    shown = f"{value.normalize():f}"
    if "percent" in kinds and any(s.kind == "percent" and s.value == value * 100 for s in said):
        right = f"{(value * 100).normalize():f}"
        return f"{place}: {right}% is typed as {right}, not as {shown}"
    if any(s.value == value for s in said):
        what = {"percent": "a percentage", "days": "a number of days"}.get(
            next(iter(kinds)), "a plain number"
        )
        return f"{place}: in “{quote}” the number {shown} is not {what}"
    return f"{place}: the number {shown} is not in the words “{quote}”"
