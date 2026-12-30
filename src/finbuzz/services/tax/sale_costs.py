"""What buying and selling costs beside the price, split as the tax law splits it: the transaction
tax never lowers a gain, the other charges do. What was assumed is named line by line."""

from __future__ import annotations

from contextlib import suppress
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from finbuzz.data.contracts import DataGap
from finbuzz.finance.money import exact, paise, percent_of, rupees
from finbuzz.finance.tax import Asset
from finbuzz.quant.costs import first_ruled_day
from finbuzz.services.kit import Context, Fact
from finbuzz.services.risk.rates import Broker, Tariff, tariff
from finbuzz.services.tax.law import Law

ZERO = Decimal(0)
TYPED = "as you entered it"


@dataclass(frozen=True)
class Costs:
    buying: Decimal
    """Without the transaction tax: part of the cost."""
    selling: Decimal
    """Without the transaction tax: taken off the sale."""
    stt_bought: Decimal
    stt_sold: Decimal
    facts: tuple[Fact, ...] = ()
    """What was counted at which rate, and what was not counted."""
    notes: tuple[str, ...] = ()

    @property
    def stt(self) -> Decimal:
        return self.stt_bought + self.stt_sold


@dataclass(frozen=True)
class Order:
    kind: Asset
    quantity: Decimal
    paid: Decimal
    price: Decimal
    bought: date
    sold: date
    broker: Broker | None = None
    buying: Decimal | None = None
    selling: Decimal | None = None


def costs(ctx: Context, law: Law, order: Order, today: date) -> Costs:
    if order.kind == "share":
        return _share(ctx, order, today)
    if order.kind == "equity_fund":
        return _fund(law, order, today, sold_with_tax=True)
    if order.kind in ("debt_fund", "gold_fund", "foreign_fund", "mixed_fund"):
        return _fund(law, order, today, sold_with_tax=False)
    typed = order.buying is not None or order.selling is not None
    said = Fact(label="Charges", value=TYPED if typed else "not counted: enter what you pay")
    return Costs(order.buying or ZERO, order.selling or ZERO, ZERO, ZERO, (said,))


def _share(ctx: Context, order: Order, today: date) -> Costs:
    """The delivery charges of both days. For a day the rule book does not reach, the nearest
    one that it does."""
    notes: list[str] = []

    def rates(day: date) -> Tariff:
        try:
            return tariff(ctx, "IN", "delivery", order.broker, None, None, day)
        except DataGap:
            near = today if day > today else first_ruled_day(ctx, "IN", "delivery")
            notes.append(f"The charges of {day:%d %b %Y} are not all in the rule book, so the "
                         f"rates of {near:%d %b %Y} count for that order.")  # fmt: skip
            return tariff(ctx, "IN", "delivery", order.broker, None, None, near)

    last = rates(order.sold)
    begun = rates(order.bought)
    first = begun.bill("buy", order.paid, order.quantity)  # type: ignore[arg-type]
    second = last.bill("sell", order.price, order.quantity)  # type: ignore[arg-type]
    bought, sold = first.lines.get("STT", ZERO), second.lines.get("STT", ZERO)
    if order.buying is not None and order.selling is not None:
        facts = [Fact(label="Charges without transaction tax", value=TYPED)]
    else:
        facts = [*last.facts]
        notes += [*begun.notes, *last.notes]
    return Costs(
        first.total - bought if order.buying is None else order.buying,
        second.total - sold if order.selling is None else order.selling,
        bought, sold, tuple(facts), tuple(dict.fromkeys(notes)),
    )  # fmt: skip


def _fund(law: Law, order: Order, today: date, *, sold_with_tax: bool) -> Costs:
    """Units bought from the fund house and given back to it."""
    into, out = order.paid * order.quantity, order.price * order.quantity
    stamp = ZERO
    with suppress(DataGap):  # Before July 2020 there was none.
        stamp = paise(percent_of(exact(law("fund.stamp_duty", order.bought)), into))  # type: ignore[arg-type]
    bought = sold = ZERO
    if sold_with_tax:
        rate = exact(law("stt.fund.sell", min(order.sold, today)))  # type: ignore[arg-type]
        paid_first = exact(law("stt.fund.buy", min(order.bought, today)))  # type: ignore[arg-type]
        bought, sold = rupees(percent_of(paid_first, into)), rupees(percent_of(rate, out))
    load = TYPED if order.selling is not None else "not counted: enter it if your fund takes one"
    traded = [Fact(label="Brokerage and charges of an exchange-traded fund (ETF)",
                   value="not counted: enter them if you trade it on the exchange")]  # fmt: skip
    if order.buying is not None and order.selling is not None:
        traded = []
    return Costs(
        stamp if order.buying is None else order.buying, order.selling or ZERO,
        bought, sold,
        (Fact(label="Exit load", value=load), *traded),
    )  # fmt: skip
