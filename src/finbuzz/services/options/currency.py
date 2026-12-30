"""Rupee pairs on the exchange: only against a real payment, in whole contracts, never above it."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.options.common import MARGIN, SERVICE, example_end, percent, rupees
from finbuzz.services.saving import local_day
from finbuzz.services.tax.law import title
from finbuzz.services.words import show

Pair = Literal["USDINR", "EURINR", "GBPINR", "JPYINR"]
MOVES = (-0.1, -0.05, 0.0, 0.05, 0.1)
QUOTED = {"JPYINR": 100}


class CurrencyInput(Given):
    pair: Pair = Field(description="The rupee pair")
    direction: Literal["pay", "receive"] = Field(
        description="pay: you will have to pay foreign money, such as fees abroad. receive: "
        "foreign money will come to you"
    )
    amount: Decimal = Field(gt=0, le=Decimal("1e10"), description="How much, in the foreign money")
    due: date = Field(description="The day of the payment")
    agreed: bool = Field(
        False, description="Tick it if the payment is really agreed or certain to come: an "
        "invoice, a fee letter, a loan. The RBI allows these contracts only against one"
    )  # fmt: skip
    hedged: Decimal = Field(
        Decimal(0), ge=0, description="How much of it is covered already, here or with a bank"
    )
    spot: Decimal | None = Field(
        None, gt=0, description="Rupees for one unit now; for JPY for 100. Empty: looked up"
    )
    future: Decimal | None = Field(
        None, gt=0, description="Price of the future that ends after the payment"
    )
    usdinr: Decimal | None = Field(
        None, gt=0, description="Rupees for one US dollar, for the other pairs. Empty: looked up"
    )
    other_open: Decimal = Field(
        Decimal(0), ge=0, description="Your other open contracts on all rupee pairs, in US dollars"
    )


@capability(
    id="options.currency", service=SERVICE, title="Rupee pairs: cover a foreign payment",
    does="How many currency futures cover a payment in foreign money, what they change, and "
    "whether the RBI's conditions allow them", items=("X-AF-14",), private=True,
    example=lambda: {"pair": "USDINR", "direction": "pay", "amount": 24500, "due": example_end(3),
             "spot": 92.4, "future": 93.1},
)  # fmt: skip
def currency(ctx: Context, given: CurrencyInput) -> Answer:
    today = local_day("IN")
    ctx.own("the payment you entered")
    rules = _Rules(ctx, today)
    _allowed(given, rules, today)
    size = dict(rules("fx.contract_size"))[given.pair]
    each = QUOTED.get(given.pair, 1)
    spot, notes = _rate(ctx, given.pair, given.spot, today, each)
    open_ = given.amount - given.hedged
    contracts = int(open_ // size)
    covered = contracts * size
    _within(ctx, given, rules, covered, spot / each, today)
    price = float(given.future or spot)
    sign = 1 if given.direction == "pay" else -1
    rows = []
    for move in MOVES:
        then = spot * (1 + move)
        plain = float(open_) * then / each
        # Bought against a payment, sold against money that comes in.
        gain = sign * covered * (then - price) / each
        rows.append([percent(move), round(then, 4), round(plain, 2), round(gain, 2),
                     round(plain - sign * gain, 2)])  # fmt: skip
    pays = given.direction == "pay"
    foreign = given.pair[:3]
    said = "cost" if pays else "bring"
    if not contracts:
        raise CannotDo(f"one contract is {show(size)} {foreign}, more than the "
                       f"{show(float(open_))} that are still open. A bank can cover small sums",
                       "less_than_lot")  # fmt: skip
    return Answer(
        headline=f"{'Buy' if pays else 'Sell'} {contracts} contracts to cover {show(covered)} of "
        f"{show(float(open_))} {foreign}. The covered part would then {said} about "
        f"{rupees(covered * price / each)}, wherever the rupee goes."
        + ("" if given.future else " That is with today's rate: the price of the future, which "
           "you did not enter, decides the real sum."),
        facts=[
            Fact(label="Contracts", value=contracts, how="open sum / size of one, rounded down"),
            Fact(label="Size of one contract", value=size, unit=foreign),
            Fact(label="Covered", value=covered, unit=foreign),
            Fact(label="Not covered", value=float(open_ - covered), unit=foreign),
            Fact(label="Rate now", value=round(spot, 4), unit="INR",
                 how=f"for {each} {foreign}" if each > 1 else ""),
            Fact(label="A move of one paisa in the rate changes the contracts by", unit="INR",
                 value=round(covered / each * 0.01, 2)),
            Fact(label="Cost of the cover against today's rate", unit="INR",
                 value=None if given.future is None else
                 round(sign * covered * (price - spot) / each, 2),
                 how="(future - rate now) x covered sum; below zero is in your favour"),
        ],
        tables=[
            Table(title=f"What the payment would {said}",
                  columns=["Move", "Rate", "Without contracts", "Gain on contracts", "Together"],
                  units=["%", "INR", "INR", "INR", "INR"], rows=rows),
            rules.table(),
        ],
        charts=[Chart(title=f"What the payment would {said}", unit="INR",
                      x=[f"{r[0]:+g}%" for r in rows],
                      series={"Without contracts": [r[2] for r in rows],
                              "With contracts": [r[4] for r in rows]})],
        notes=[
            "The contracts stop a loss and also a gain. Losses on them are paid every day in cash, "
            "long before your payment is due.",
            "The future and the real rate need not move by exactly the same, and the contract ends "
            "on another day than your payment. The sums are close and not exact.",
            *(["Enter the price of the future: until then today's rate stands for it."]
              if given.future is None else []),
            "Keep the papers of the payment: your broker or the exchange can ask for them. This is "
            "a calculation and no legal advice.", MARGIN, *notes, *rules.notes(),
        ],
        data={"contracts": contracts, "covered": covered, "size": size},
        status="ok" if given.future else "partial",
        reason_code="" if given.future else "no_future_price", as_of=today, market="IN",
    )  # fmt: skip


class _Rules:
    def __init__(self, ctx: Context, today: date) -> None:
        self._data, self._today, self.used = ctx.data, today, {}

    def __call__(self, name: str) -> object:
        self.used[name] = self._data.rule(name, self._today)
        return self.used[name].value

    def table(self) -> Table:
        return Table(
            title="Conditions that were checked",
            columns=["Condition", "Value", "Unit", "From", "Verified", "Page"],
            rows=[[title(r.name), ", ".join(f"{a} {show(b)}" for a, b in r.value)
                   if isinstance(r.value, list) else show(r.value), r.unit, r.start, r.verified,
                   r.link] for r in self.used.values()],
        )  # fmt: skip

    def notes(self) -> list[str]:
        names = ", ".join(title(r.name) for r in self.used.values() if not r.verified)
        return [f"Not verified against the official page: {names}."] if names else []


def _allowed(given: CurrencyInput, rules: _Rules, today: date) -> None:
    """Everything outside the RBI's conditions is refused, and never worked out."""
    if rules("fx.only_against_exposure") and not given.agreed:
        raise CannotDo(
            "the RBI allows contracts on rupee pairs only to cover a real payment in foreign "
            "money. To bet on the rate is not allowed. Tick the box if there is such a payment",
            "no_exposure",
        )
    if given.due <= today:
        raise CannotDo("the payment must still be ahead")
    months = int(rules("fx.longest_months"))  # type: ignore[call-overload]
    if given.due > _later(today, months):
        raise CannotDo(f"these contracts run for at most {months} months. For a later payment ask "
                       "your bank", "too_long")  # fmt: skip
    if given.hedged >= given.amount:
        raise CannotDo("the payment is covered already. The same payment may not be covered twice",
                       "covered_twice")  # fmt: skip


def _later(day: date, months: int) -> date:
    years, month = divmod(day.month - 1 + months, 12)
    return date(day.year + years, month + 1, min(day.day, 28))


def _within(
    ctx: Context, given: CurrencyInput, rules: _Rules, covered: int, one: float, today: date
) -> None:
    """The limit is in US dollars for all pairs together."""
    most = float(rules("fx.without_proof_up_to"))  # type: ignore[arg-type]
    dollars = float(covered)
    if given.pair != "USDINR":
        dollar, _ = _rate(ctx, "USDINR", given.usdinr, today, 1)
        dollars = covered * one / dollar
    if dollars + float(given.other_open) > most:
        raise CannotDo(
            f"with your other contracts that is more than {show(most)} US dollars. Above that the "
            "payment must be shown first. Ask your bank", "above_limit",
        )  # fmt: skip


def _rate(
    ctx: Context, pair: str, typed: Decimal | None, today: date, each: int
) -> tuple[float, list[str]]:
    if typed is not None:
        return float(typed), []
    try:
        bar = ctx.data.bars(pair, today - timedelta(10), market="FX").last
    except DataGap as gap:
        raise CannotDo(f"there is no recent rate of {pair}: {gap.reason}. Enter it",
                       "no_rate") from gap  # fmt: skip
    return bar.close * each, [f"The rate of {pair} is that of {bar.day:%d %b %Y}."]
