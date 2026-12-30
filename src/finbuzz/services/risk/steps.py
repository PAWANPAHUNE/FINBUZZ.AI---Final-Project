"""What to do about each thing that speaks against a trade, in the order a beginner can do it.

First what is typed in a moment, then what is said or written once, then what needs a look
elsewhere, and last what only time settles.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from finbuzz.services.kit import Table

STEPS = {
    "order": "Fill in the price, the quantity and the stop of the order.",
    "side": "Put the stop below your price, or above it when you sell first.",
    "symbol": "Look up the exchange symbol of the share on your broker's page and correct it.",
    "exchange": "Change the order to one the exchange takes: whole shares or lots, a price on its "
    "price step, and no short sale for delivery.",
    "entry": "Compare the entry and the stop with the price on your broker's screen.",
    "typed": "Check the prices you typed: one looks like a slip.",
    "price": "Enter the price now of {names} under prices now; your broker's screen shows it.",
    "size": "Order fewer shares: the service Position size gives the number that fits.",
    "planned": "Order fewer shares or use a closer stop, to lose no more than you planned.",
    "money": "Order fewer shares, or enter the money that is free on your broker's screen. An "
    "order that passed today counts until you say that you did not place it, or enter it in your "
    "journal.",
    "together": "Place fewer of these orders now, or use closer stops: every stop can be hit on "
    "one day.",
    "plan": "Write the trade in your journal as an idea with its entry and stop, then check again.",
    "idea": "Choose the idea in your journal that this order belongs to, or leave it out.",
    "rules": "Answer each of your own rules for this trade.",
    "posture": "Do the market posture check and say its result in the service Say it once.",
    "broker": "Enter your broker's charges once, in the service Say it once.",
    "journal": "Say in the service Say it once that all your trades are in this journal, or enter "
    "the others under held elsewhere.",
    "first": "If this is your first trade, say so in the service Say it once; if not, enter your "
    "trades in the journal.",
    "holding_stop": "Give each holding a stop in your journal that its price has not reached.",
    "holding_name": "Correct the symbol of the holding that nobody knows.",
    "portfolio": "Save your holdings again with the numbers of today, or enter what you hold of "
    "this share under held elsewhere.",
    "split": "Record the split or bonus in your journal.",
    "correction": "Try again later: splits and bonuses come from Yahoo Finance. If it stays, check "
    "on the exchange's page whether the share had one.",
    "times": "Correct your last sales in the journal and add their times.",
    "band": "Look up today's price band of the share on the exchange's page and enter it.",
    "charges": "Enter the charge rates from your broker's page under rates.",
    "lot": "Look up the lot size on the exchange's page and order whole lots.",
    "option": "Compare the price of the option with your broker's screen; Finbuzz cannot check it.",
    "events": "Look up on the exchange's page whether results are due before you decide.",
    "sold_option": "Look at the sold option yourself: Finbuzz cannot say how much it may lose.",
    "past": "Look at the result of this month in your broker's account: an older price is missing.",
    "switch": "Find out why orders were stopped, and allow them again when all is well.",
    "loss_limit": "Do not trade now: the stop ends by itself after the day, week or month it is "
    "for.",
    "pause": "Do not trade now: the pause ends by itself after the full trading days you set.",
    "calm": "Wait until your calm hours after the loss are over.",
}


@dataclass(frozen=True)
class Finding:
    decision: str
    check: str
    why: str
    fix: str


def next_steps(findings: Iterable[Finding], prices_needed: Sequence[str]) -> list[dict]:
    """Each step once, with everything it settles."""
    because: dict[str, list[str]] = {}
    for one in findings:
        because.setdefault(one.fix, []).append(one.why)
    names = ", ".join(prices_needed) or "the shares named here"
    return [
        {"fix": fix, "do": do.format(names=names), "because": list(dict.fromkeys(because[fix]))}
        for fix, do in STEPS.items() if fix in because
    ]  # fmt: skip


def table(steps: Sequence[dict]) -> Table:
    return Table(
        title="What to do next", columns=["Step", "What to do", "Because"],
        rows=[[n, s["do"], "; ".join(s["because"])] for n, s in enumerate(steps, 1)],
    )  # fmt: skip
