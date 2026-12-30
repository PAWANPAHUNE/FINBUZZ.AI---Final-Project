"""What each purchase, sale and split does to a trade. Pure arithmetic, no database.

The same functions record a trade and work it out again after a correction, so the two can never
give different results.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import Field

from finbuzz.services.kit import Given

ZERO = Decimal(0)
WAITING = ("idea", "entry_ready")
OPEN = ("active", "partly_closed")
ENDED = ("closed", "invalidated")
SALES = ("reduced", "closed", "invalidated")
Money = Annotated[Decimal, Field(gt=0, le=Decimal("1e12"))]


class NotPossible(ValueError):
    """The change does not fit what is saved. The text is shown to the user."""


class Deal(Given):
    """One purchase or sale that really happened."""

    quantity: Money = Field(description="Number of shares, or of lots for a future")
    price: Money = Field(description="Price you got for one share")
    day: date = Field(description="Day of the trade")
    charges: Decimal = Field(
        ZERO,
        ge=0,
        le=Decimal("1e9"),
        description="Charges of this order, from the contract note",
    )
    at: datetime | None = Field(None, description="Exact time at the exchange, if you know it")
    note: str = Field("", max_length=2000, description="Anything worth remembering")


def sign(row: dict) -> int:
    return -1 if row["short"] else 1


def figure(value: Decimal) -> str:
    return f"{value.normalize():f}"


def whole(row: dict, quantity: Decimal) -> None:
    if quantity != quantity.to_integral_value() and (
        row["market"] == "IN" or row["point_value"] != 1
    ):
        raise NotPossible("only whole shares or lots can be traded here")


def opened(row: dict, deal: Deal, stop: Decimal | None) -> dict:
    whole(row, deal.quantity)
    lost = None
    if stop is not None:
        gap = (deal.price - stop) * sign(row)
        lost = max(gap, ZERO) * deal.quantity * row["point_value"] or None
    return {
        "status": "active", "opened_on": deal.day, "quantity": deal.quantity,
        "average_entry": deal.price, "bought": deal.quantity, "entry_charges_left": deal.charges,
        "risk_at_open": lost,
    }  # fmt: skip


def added(row: dict, deal: Deal) -> dict:
    whole(row, deal.quantity)
    quantity = row["quantity"] + deal.quantity
    paid = row["quantity"] * row["average_entry"] + deal.quantity * deal.price
    return {
        "quantity": quantity, "average_entry": paid / quantity,
        "bought": row["bought"] + deal.quantity,
        "entry_charges_left": row["entry_charges_left"] + deal.charges,
    }  # fmt: skip


def reduced(row: dict, deal: Deal, reason: str, wrong: bool) -> tuple[str, dict, Decimal]:
    """The kind of event, the changes and the result after the charges of both sides."""
    if deal.quantity > row["quantity"]:
        raise NotPossible(f"you hold {figure(row['quantity'])}, so you cannot sell more")
    if deal.quantity != row["quantity"]:
        whole(row, deal.quantity)
    entry_part = row["entry_charges_left"] * deal.quantity / row["quantity"]
    gross = (deal.price - row["average_entry"]) * deal.quantity * row["point_value"] * sign(row)
    gained = gross - entry_part - deal.charges
    left = row["quantity"] - deal.quantity
    changes = {
        "quantity": left, "entry_charges_left": row["entry_charges_left"] - entry_part,
        "realised": row["realised"] + gained, "status": "partly_closed",
    }  # fmt: skip
    if left:
        return "reduced", changes, gained
    kind = "invalidated" if wrong else "closed"
    changes |= {
        "status": kind, "closed_on": deal.day, "close_reason": reason, "next_review": None,
        "entry_charges_left": ZERO,
    }  # fmt: skip
    return kind, changes, gained


def divided(row: dict, factor: Decimal) -> dict:
    return {name: row[name] * factor for name in ("quantity", "bought")} | {
        "average_entry": row["average_entry"] / factor
    }


def again(row: dict, events: list[dict], deals: dict[int, Deal | None]) -> tuple[dict, dict]:
    """The trade worked out from its first purchase, with other values for some events.

    `deals`: the corrected deal by event id, or None for one that never happened. Gives the new
    values of the trade, and for each event that is different now what must stand there instead.
    """
    was_ready = any(e["kind"] == "ready" for e in events)
    now = row | {
        "status": "entry_ready" if was_ready else "idea", "quantity": ZERO, "bought": ZERO,
        "average_entry": None, "entry_charges_left": ZERO, "realised": ZERO, "risk_at_open": None,
        "opened_on": None, "closed_on": None, "close_reason": "",
    }  # fmt: skip
    instead: dict[int, dict] = {}
    last: date | None = None
    for event in events:
        if event["kind"] not in ("opened", "added", *SALES, "split") or (
            event["quantity"] is None and event["kind"] != "split"
        ):
            continue
        if event["id"] in deals and deals[event["id"]] is None:
            instead[event["id"]] = {"kind": "removed", "status": now["status"]}
            continue
        if last and _day(event, deals) < last:
            raise NotPossible("with this day the entries are no longer in their order")
        last = _day(event, deals)
        kind, changes, gained = _one(now, event, deals.get(event["id"]) or _deal(event))
        now = now | changes
        shown = {"kind": kind, "status": now["status"], "realised": gained}
        if event["kind"] != "split" and (
            event["id"] in deals or shown != {name: event[name] for name in shown}
        ):
            instead[event["id"]] = shown
    if now["status"] in ENDED:
        now["next_review"] = None
    return now, instead


def _day(event: dict, deals: dict[int, Deal | None]) -> date:
    new = deals.get(event["id"])
    return new.day if new else event["day"]


def _deal(event: dict) -> Deal | None:
    if event["quantity"] is None:
        return None
    return Deal(**{n: event[n] for n in ("quantity", "price", "day", "charges", "at")})


def _one(now: dict, event: dict, deal: Deal | None) -> tuple[str, dict, Decimal | None]:
    if now["status"] in ENDED:
        raise NotPossible("with this change nothing would be left for the entries after it")
    if event["kind"] == "opened":
        stop = event["details"].get("stop")
        return "opened", opened(now, deal, Decimal(stop) if stop else None), None
    if now["status"] not in OPEN:
        raise NotPossible("the first purchase is needed by the entries after it")
    if event["kind"] == "split":
        return "split", divided(now, Decimal(event["details"]["factor"])), None
    if event["kind"] == "added":
        return "added", added(now, deal), None
    reason = event["details"].get("reason", "")
    wrong = event["kind"] == "invalidated" or reason == "proven wrong"
    return reduced(now, deal, reason, wrong)
