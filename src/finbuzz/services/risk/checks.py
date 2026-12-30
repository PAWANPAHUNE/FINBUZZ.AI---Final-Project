"""The rules of the check before a trade. Pure: everything they judge is handed to them."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from finbuzz.services.kit import Given
from finbuzz.services.risk.breaker import Reason
from finbuzz.services.risk.common import Positive
from finbuzz.services.risk.limits import RiskLimits
from finbuzz.services.risk.losses import within
from finbuzz.services.risk.quotes import Quote, about_band, about_entry
from finbuzz.services.risk.rates import Segment
from finbuzz.services.risk.rules import APPLIES, RuleId
from finbuzz.services.risk.steps import Finding
from finbuzz.services.risk.totals import Sum
from finbuzz.services.theses import store
from finbuzz.services.theses.ledger import figure
from finbuzz.services.theses.store import Symbol

GO, LOOK, NO = "GO", "REVIEW_REQUIRED", "NO_GO"
NEAR_PLAN = Decimal(1)
"""Percent between the planned entry and the real one. Our own choice."""
CONTRACTS = ("future", "option")
RANK = (GO, "NO_ACTIONABLE_ORDERS", LOOK, NO)


class RuleAnswer(Given):
    rule: RuleId = Field(description="Short name of your rule")
    answer: Literal["followed", "not_applicable", "exception"] = Field(
        description="Do you keep the rule in this trade?"
    )
    note: str = Field("", max_length=1000, description="Needed for an exception: why")


class Order(Given):
    symbol: Symbol = Field(description="Exchange symbol, such as INFY")
    action: Literal["order", "watch"] = Field(
        "order", description="order: you want to place it now. watch: only on your list"
    )
    in_plan: bool = Field(
        False,
        description="Tick if this entry was written down elsewhere before. An idea in your "
        "journal with this entry and stop is found by itself",
    )
    entry: Positive | None = Field(None, description="Price you would pay")
    stop: Positive | None = Field(None, description="Price at which you give up")
    quantity: Positive | None = Field(None, description="Shares, or units for a future")
    short: bool = Field(False, description="Tick if you sell first")
    planned_risk: Decimal | None = Field(
        None,
        ge=0,
        description="Loss you planned for, in money, without charges. Left out, it is worked out",
    )
    band: Decimal | None = Field(
        None,
        gt=0,
        le=100,
        description="Price band of the share today, in percent, as the exchange shows it",
    )
    idea: UUID | None = Field(
        None, description="The idea in your journal, if there is one",
        json_schema_extra={"widget": "idea"},
    )  # fmt: skip
    rules: Annotated[list[RuleAnswer], Field(max_length=100)] = Field(
        [],
        description="Your answer to each of your own rules",
        json_schema_extra={"widget": "rules"},
    )


def of_market(posture: str, state: str, asked: Sequence[Reason]) -> list[Finding]:
    found = []
    if posture in ("REDUCE_ONLY", "CASH_PRIORITY"):
        why = f"the posture is {posture}"
        found.append(Finding(NO, "Market posture", why, fix="posture"))
    elif posture != "NEW_ENTRY_ALLOWED":
        found.append(Finding(LOOK, "Market posture", "the posture is not known", fix="posture"))
    found += [
        Finding(NO if a.state in ("HALTED", "COOLDOWN") else LOOK, "Loss stop", a.why, a.fix)
        for a in asked
    ]
    if state != "TRADING_ALLOWED" and not asked:
        found.append(Finding(LOOK, "Loss stop", state, fix="past"))
    return found


def after_loss(losses: Sequence[tuple[str, datetime]], at: datetime, hours: int) -> list[Finding]:
    """A trade soon after a loss is often made to win the money back."""
    recent = within(losses, at, hours)
    if not recent:
        return []
    why = f"a loss in {', '.join(recent)} in the last {hours} hours"
    return [Finding(NO, "Calm after a loss", why, fix="calm")]


def of_order(order: Order, limits: RiskLimits, total: Sum, with_: str) -> list[Finding]:
    """`total` is the share as a whole, this order included. `with_` names what else counts."""
    found, account = [], limits.account
    if order.stop is None:
        found.append(Finding(NO, "Stop", "there is no stop", fix="order"))
    if order.entry is None or order.quantity is None:
        found.append(Finding(LOOK, "Size", "the price or the quantity is missing", fix="order"))
    if total.value > account * limits.most_position / 100:
        why = f"the position is larger than your limit{with_}"
        found.append(Finding(NO, "Size", why, fix="size"))
    if _wrong_side(order):
        why = "the stop is on the wrong side of the price"
        return [*found, Finding(NO, "Stop", why, fix="side")]
    if total.risk > account * limits.risk_per_trade / 100:
        why = f"the loss at the stop is above your limit{with_}"
        found.append(Finding(NO, "Risk", why, fix="size"))
    planned, loss = order.planned_risk, at_stop(order)
    if planned is not None and loss is not None and loss > planned:
        why = f"the loss at the stop, {figure(loss)} without charges, is more than you planned"
        found.append(Finding(NO, "Risk", why, fix="planned"))
    return found + [Finding(LOOK, "Size and risk", u.why, u.fix) for u in total.unknown]


def at_stop(order: Order) -> Decimal | None:
    """The loss without charges, as people work it out by hand."""
    if order.entry is None or order.stop is None or order.quantity is None or _wrong_side(order):
        return None
    return abs(order.entry - order.stop) * order.quantity


def fits(order: Order, idea: dict) -> bool:
    """Whether the idea is a written plan for this order: its entry, and no more room to lose."""
    entry, stop = idea["planned_entry"], idea["stop"]
    if None in (entry, stop, order.entry, order.stop) or idea["short"] != order.short:
        return False
    near = abs(order.entry / entry - 1) * 100 <= NEAR_PLAN
    return near and (order.stop <= stop if order.short else order.stop >= stop)


def of_plan(order: Order, ideas: Sequence[dict]) -> tuple[list[Finding], dict | None]:
    """The idea that this order carries out. `ideas`: the one named, or all that wait."""
    plan = next((i for i in ideas if fits(order, i)), None)
    if order.in_plan or plan:
        return [], plan
    why = "the entry is not in a written plan"
    if ideas:
        entry, stop = (figure(v) if v else "nothing" for v in (ideas[0]["planned_entry"],
                                                              ideas[0]["stop"]))  # fmt: skip
        why += f": your idea of {ideas[0]['made_on']:%d %b} has the entry {entry} and stop {stop}"
    return [Finding(NO, "Written plan", why, fix="plan")], None


def _wrong_side(order: Order) -> bool:
    if order.entry is None or order.stop is None:
        return False
    return order.stop <= order.entry if order.short else order.stop >= order.entry


def _reached(stop: Decimal, last: Decimal, short: bool) -> bool:
    return stop <= last if short else stop >= last


def of_price(order: Order, quote: Quote, widest: Decimal | None, segment: Segment) -> list[Finding]:
    """An entry the exchange would refuse, or that may be a slip of the finger."""
    if not quote.known:
        return [Finding(LOOK, "Price", quote.problem, fix="symbol")]
    if quote.needs_price:
        return [Finding(LOOK, "Price", quote.problem, fix="price")]
    found = []
    if quote.problem:
        found.append(Finding(LOOK, "Price", quote.problem, fix="typed" if quote.typed else "entry"))
    if segment == "option":
        why = "the price of an option cannot be checked here"
        return [*found, Finding(LOOK, "Price", why, fix="option")]
    if quote.last is None:
        return found
    if order.stop is not None and _reached(order.stop, quote.last, order.short):
        why = f"the last price, {figure(quote.last)}, is already at or beyond your stop"
        found.append(Finding(LOOK, "Price", why, fix="entry"))
    if order.entry is None:
        return found
    if order.band is None and widest is None:
        why = "the price bands of the exchange are not known"
        return [*found, Finding(LOOK, "Price", why, fix="band")]
    said = about_entry(order.entry, quote.last, order.band, widest, "")
    return [*found, Finding(LOOK, "Price", said, fix="entry")] if said else found


@dataclass(frozen=True)
class Exchange:
    market: str
    segment: Segment
    step: Decimal | None
    lot: int | None
    """Units in one contract, or None when nobody knows it. 1 for shares."""


def of_exchange(order: Order, asks: Exchange) -> list[Finding]:
    """Orders that the exchange refuses, or that it may refuse."""
    found = []
    if asks.market == "IN" and order.short and asks.segment == "delivery":
        why = "shares can be sold short only within the day, not for delivery"
        found.append(Finding(NO, "Exchange", why, fix="exchange"))
    whole = asks.market == "IN" or asks.segment in CONTRACTS
    if whole and order.quantity is not None and order.quantity % 1:
        found.append(Finding(NO, "Exchange", "the quantity must be a whole number", fix="exchange"))
    elif order.quantity is not None and asks.segment in CONTRACTS:
        if asks.lot is None:
            why = "the lot size of this contract is not known"
            found.append(Finding(LOOK, "Exchange", why, fix="lot"))
        elif order.quantity % asks.lot:
            why = f"the quantity must be a multiple of the lot size of {asks.lot}"
            found.append(Finding(NO, "Exchange", why, fix="exchange"))
    for name, price in (("entry", order.entry), ("stop", order.stop)):
        if price is not None and asks.step and price % asks.step:
            why = f"the {name} {figure(price)} does not fit the price step of {figure(asks.step)}"
            found.append(Finding(LOOK, "Exchange", why, fix="exchange"))
    return found


def band_notes(order: Order, quote: Quote, narrowest: Decimal, market: str) -> list[str]:
    """What cannot stop an order, but must be said."""
    if market != "IN" or quote.last is None:
        return []
    return about_band(order.stop, quote.last, order.band, narrowest, name=quote.symbol)


def of_rules(order: Order, held: Sequence[dict]) -> list[Finding]:
    """Your word is recorded, not checked. An exception is never waved through."""
    answers = {a.rule: a for a in order.rules}
    found = []
    if len(answers) != len(order.rules):
        found.append(Finding(LOOK, "Your rules", "a rule is answered twice", fix="rules"))
    for rule in held:
        if rule["state"] not in APPLIES:
            continue
        said = answers.get(rule["rule_id"])
        if said is None or (said.answer == "exception" and not said.note):
            why = f"no answer to: {rule['text']}"
        elif said.answer == "exception":
            why = f"exception to: {rule['text']} ({said.note})"
        else:
            continue
        found.append(Finding(LOOK, "Your rules", why, fix="rules"))
    unknown = set(answers) - {r["rule_id"] for r in held}
    if unknown:
        names = ", ".join(sorted(unknown))
        found.append(Finding(LOOK, "Your rules", f"there is no rule called {names}", fix="rules"))
    return found


def of_idea(order: Order, here: Quote, idea: dict | None, market: str) -> list[Finding]:
    if idea is None:
        return [Finding(LOOK, "Idea", "there is no such idea in your journal", fix="idea")]
    wrong = []
    if idea["status"] in store.ENDED:
        wrong.append(f"the idea is already {idea['status']}")
    if idea["market"] != market:
        wrong.append(f"the idea is for the market {idea['market']}")
    if idea["symbol"] not in (order.symbol, here.symbol):
        wrong.append(f"the idea is about {idea['symbol']}")
    if idea["short"] != order.short:
        wrong.append("the idea is in the other direction")
    return [Finding(LOOK, "Idea", why, fix="idea") for why in wrong]


def verdict(found: Sequence[Finding]) -> str:
    return max((f.decision for f in found), key=RANK.index, default=GO)
