"""What the inspection of a filled-in form has found so far, and the names of its fields."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import NamedTuple

from finbuzz.quant.formula import Node
from finbuzz.services.strategy.meaning import Read, Stretch
from finbuzz.services.strategy.said import Said, plain


class Fault(NamedTuple):
    text: str
    """Fixed words, for the person as well as for the model."""
    hard: bool = True
    """False: it may be right all the same, so in the end it is only told."""


@dataclass
class Found:
    whole: str
    """The description as `plain` writes it. Every place below is a place in it."""
    said: list[Said] = field(default_factory=list)
    faults: list[Fault] = field(default_factory=list)
    counted: list[str] = field(default_factory=list)
    """How the person's words were counted or read, a sentence for each."""
    filled: list[str] = field(default_factory=list)
    """What a rule needs and the person did not name, such as the days of an RSI."""
    quotes: list[str] = field(default_factory=list)
    used: set[tuple[int, int]] = field(default_factory=set)
    """The places of the person's figures that something in the form stands for."""
    names: list[str] = field(default_factory=list)
    """The single shares, as the person calls them."""
    bought: Node | None = None
    """The rule to buy, when its words hold it. "Sell when it is above 70" refers to it."""
    rules: list[tuple[str, Node, Read]] = field(default_factory=list)
    """Each rule with the names of its open readings, and the words it stands on."""
    lost: list[str] = field(default_factory=list)
    """The parts of the description with a figure that nothing in the form stands for."""

    strange: list[str] = field(default_factory=list)
    """The words that nothing in the form stands for."""

    def uses(self, said: Said, quote: str) -> None:
        """Marked wherever the same quote stands."""
        places = places_of(quote, self.whole)
        inside = [said.at[0] - p.start for p in places if p.start <= said.at[0] < p.end]
        starts = {p.start + at for p in places for at in inside}
        self.used |= {s.at for s in self.said if s.at[0] in starts and s.value == said.value}
        self.tell(said.told)

    def fault(self, text: str, *, hard: bool = True) -> None:
        if text not in [f.text for f in self.faults]:
            self.faults.append(Fault(text, hard))

    def tell(self, text: str) -> None:
        if text and text not in self.counted:
            self.counted.append(text)

    def fill(self, text: str) -> None:
        if text not in self.filled:
            self.filled.append(text)

    def figures(self, quote: str) -> list[Said]:
        """The figures that begin in a quote, read with everything that stands around them."""
        places = places_of(quote, self.whole)
        return [s for s in self.said if any(p.start <= s.at[0] < p.end for p in places)]


def places_of(quote: str, whole: str) -> list[Stretch]:
    """Where a quote stands by itself: "15" does not stand in "150"."""
    if not quote:
        return []
    begin = r"(?<!\w)" if quote[0].isalnum() else ""
    end = r"(?!\w)" if quote[-1].isalnum() else ""
    return [Stretch(*m.span()) for m in re.finditer(begin + re.escape(quote) + end, whole)]


PLACES = {
    "buy": "the rule to buy", "sell_when": "the rule to sell", "first": "which share comes first",
    "only_when": "the rule on the index for buying",
    "sell_market": "the rule on the index for selling",
    "stop_percent": "the stop", "stop_atr": "the stop in ATR",
    "trail_percent": "the stop that follows", "trail_atr": "the stop that follows, in ATR",
    "target_percent": "the target",
    "after_days": "the days until the sale", "at_least_days": "the shortest time",
    "risk_percent": "the risk of a trade", "weight_percent": "the size of a purchase",
    "amount": "the sum for a purchase", "volatility_target_percent": "the volatility",
    "positions": "the most shares at a time", "most_in_one_percent": "the most in one share",
    "fee_per_order": "the fee of an order", "fee_percent": "the fee in percent",
    "slippage_percent": "the slippage", "most_of_volume_percent": "the share of the volume",
}  # fmt: skip
RULES = ("buy", "sell_when", "first", "only_when", "sell_market")
FIGURES = tuple(name for name in PLACES if name not in RULES)


def quoted(found: Found, place: str, words: str) -> str:
    """The person's words, or nothing when they never wrote them."""
    quote = plain(words).strip(" .,;:\"'")
    if len(quote) < 2 or not places_of(quote, found.whole):
        found.fault(f"{place}: the description does not hold the words “{words.strip()[:80]}”")
        return ""
    found.quotes.append(quote)
    return quote
