"""The one place where charge rates come in: typed by the user, or from the dated rule book."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import ConfigDict, Field

from finbuzz.data.contracts import DataGap
from finbuzz.data.titles import of_rule
from finbuzz.finance import charges
from finbuzz.finance.charges import Bill, Plan, Rates, UsRates
from finbuzz.services.kit import CannotDo, Context, Fact, Given
from finbuzz.services.risk.common import Percent

Segment = Literal["delivery", "intraday", "future", "option"]
# The names in src/finbuzz/data/rules, by segment. Change them here if the rule book does.
SHARED = {"sebi": "sebi.turnover_fee", "gst": "gst.broker_services"}
NAMES: dict[str, dict[str, str]] = {
    segment: SHARED | {
        "stt_buy": f"stt.{segment}.buy", "stt_sell": f"stt.{segment}.sell",
        "stamp_buy": f"stamp_duty.{segment}.buy", "exchange": f"exchange_charge.nse.{segment}",
    }
    for segment in ("delivery", "intraday", "future", "option")
}  # fmt: skip
ETF = {"stt_buy": "stt.etf.buy", "stt_sell": "stt.etf.sell"}
"""In the place of the tax on a share, for units that are kept overnight."""
AS_ETF = ("Counted as an ETF on Indian shares. One on gold, silver, bonds or cash pays no STT at "
          "all.")  # fmt: skip
AS_SHARE = "Counted as a share. An ETF pays far less STT."
US_NAMES = {
    "sec_percent": "us.sec_fee.sell", "taf": "us.finra_taf.share", "taf_most": "us.finra_taf.most",
}  # fmt: skip
DEPOSITORY = "depository.cdsl.sell"
STEPS = "tick.equity"
"""A list of [highest price, step] for shares; the last highest price is null."""
CENT, USUAL_STEP = Decimal("0.01"), Decimal("0.05")
ASSUMED = "The price step is taken as 0.05, which nobody checked; enter it if yours is different."
TYPED = "The rates are the ones you typed."


class TypedRates(Given):
    """Rates from your broker's page, in percent of the traded value."""

    stt_buy: Percent = Field(description="Securities transaction tax on buying, in percent")
    stt_sell: Percent = Field(description="Securities transaction tax on selling, in percent")
    exchange: Percent = Field(description="Exchange transaction charge, in percent")
    sebi: Percent = Field(description="SEBI fee, in percent (10 rupees a crore is 0.0001)")
    stamp_buy: Percent = Field(description="Stamp duty on buying, in percent")
    gst: Percent = Field(description="GST on the fees, in percent")


class TypedUsRates(Given):
    """The two fees on sales in the United States."""

    sec_percent: Percent = Field(description="SEC fee on the value sold, in percent")
    taf: Decimal = Field(ge=0, le=1, description="FINRA fee in dollars for one share sold")
    taf_most: Decimal | None = Field(None, ge=0, description="Most FINRA fee for one order")


class Broker(Given):
    """What your broker takes. Left out, brokerage counts as zero, and the result says so."""

    model_config = ConfigDict(json_schema_extra={"yours": "broker"})

    percent: Percent | None = Field(None, description="Brokerage in percent of the order")
    most: Decimal | None = Field(None, ge=0, description="Most money taken for one order")
    flat: Decimal | None = Field(None, ge=0, description="Fixed money for one order, if it is so")
    depository: Decimal | None = Field(
        None,
        ge=0,
        description="Charge for each share name sold from delivery, before GST. Left "
        "out, only the depository's own part counts, and most brokers take more",
    )
    per_share: Decimal | None = Field(None, ge=0, description="US only: commission for one share")

    def told(self, market: str) -> bool:
        """Whether the brokerage is known. A zero that was typed is an answer."""
        fee = self.per_share if market == "US" else self.percent
        return fee is not None or self.flat is not None

    def plan(self) -> Plan:
        return Plan(percent=self.percent or 0, most=self.most, flat=self.flat)


@dataclass(frozen=True)
class Tariff:
    """`bill(side, price, quantity)` gives the charges of one order."""

    bill: Callable[[str, Decimal, int], Bill]
    notes: tuple[str, ...]
    missing: tuple[str, ...] = ()
    """Charges that count as zero because nobody gave them."""
    facts: tuple[Fact, ...] = ()
    """What was entered and what is only the usual rate, for the facts of a result."""

    def opening(self, entry: Decimal, short: bool) -> Callable[[int], Decimal]:
        """The charges of the first order alone."""
        return lambda n: self.bill("sell" if short else "buy", entry, n).total

    def round_trip(self, entry: Decimal, leave: Decimal, short: bool) -> Callable[[int], Decimal]:
        first, second = ("sell", "buy") if short else ("buy", "sell")
        return lambda n: self.bill(first, entry, n).total + self.bill(second, leave, n).total


def tariff(
    ctx: Context, market: str, segment: Segment, broker: Broker | None, typed: TypedRates | None,
    us_typed: TypedUsRates | None = None, on: date | None = None, etf: bool | None = False,
) -> Tariff:  # fmt: skip
    """`etf`: None when nobody knows whether it is one. It then counts as a share, which costs more.
    Raises DataGap when a rate is neither typed nor in the rule book."""
    plan = broker or Broker()
    told = plan.told(market)
    fits_market(market, plan)
    notes = [] if told else ["Brokerage is counted as zero. Enter your broker's plan."]
    missing = [] if told else ["brokerage"]
    if market == "US":
        _fits_us(segment, typed)
        if us_typed:
            found, more = us_typed.model_dump(), [TYPED]
        else:
            found, more = _from_rules(ctx, US_NAMES, on)
        us = UsRates(commission=plan.per_share or 0, least=plan.flat or 0, **found)
        return Tariff(lambda s, p, n: charges.us(s, p, n, us), (*notes, *more), tuple(missing),
                      (brokerage(plan, market), _rates(us_typed)))  # fmt: skip
    if us_typed:
        raise CannotDo("the US fees do not fit an Indian trade", "us_rates")
    at_home = segment == "delivery"
    if typed:
        found, more = typed.model_dump(), [TYPED]
    else:
        found, more = _from_rules(ctx, NAMES[segment] | (ETF if etf and at_home else {}), on)
        if at_home and etf is not False:
            more.append(AS_ETF if etf else AS_SHARE)
    taken, said = _depository(ctx, segment, plan, on)
    if taken is None:
        missing.append("the depository charge")
    rates = Rates(**found, dp=taken or 0)
    return Tariff(
        lambda s, p, n: charges.india(segment, s, p, n, rates, plan.plan()),
        (*notes, *more, *said), tuple(missing),
        (brokerage(plan, market), _rates(typed), *_depository_fact(segment, plan, taken)),
    )  # fmt: skip


def is_etf(ctx: Context, symbol: str, market: str) -> bool:
    try:
        return market == "IN" and ctx.data.instrument(symbol, market).kind == "etf"
    except DataGap:
        return False


def named_etf(symbol: str | None) -> bool | None:
    """By its name alone, where nothing is looked up."""
    return True if symbol and symbol.endswith(("BEES", "ETF")) else None


def _rates(typed: TypedRates | TypedUsRates | None) -> Fact:
    return Fact(label="Rates of the taxes and exchange charges",
                value="as you entered them" if typed else "from the dated rule book")  # fmt: skip


def _depository_fact(segment: Segment, plan: Broker, taken: Decimal | None) -> list[Fact]:
    if segment != "delivery":
        return []
    label = "Depository charge for each share name sold, before GST"
    if taken is None:
        return [Fact(label=label, value="not known, so left out")]
    how = "as you entered it" if plan.depository is not None else (
        "not entered, so the part of CDSL alone; most brokers take more")  # fmt: skip
    return [Fact(label=label, value=float(taken), unit="INR", how=how)]


def _depository(
    ctx: Context, segment: Segment, plan: Broker, on: date | None
) -> tuple[Decimal | None, list[str]]:
    """The charge for shares that leave the demat account, and what must be said about it."""
    if plan.depository is not None or segment != "delivery":
        return plan.depository or Decimal(0), []
    try:
        rule = ctx.data.rule(DEPOSITORY, on)
        taken = Decimal(str(rule.value))
    except (DataGap, ArithmeticError):
        return None, ["The depository charge on a sale is left out. Enter what your broker takes."]
    checked = "" if rule.verified else " (not yet checked at the official page)"
    return taken, [f"The depository charge on a sale is CDSL's own ₹{taken:f}{checked}. Most "
                   "brokers take more, so enter what yours takes."]  # fmt: skip


def brokerage(plan: Broker | None, market: str) -> Fact:
    """Whether the broker's fee is in a sum. A note is easily passed over, and then "not entered"
    is retold as "none"."""
    told = (plan or Broker()).told(market)
    return Fact(label="Brokerage", value="as you entered it" if told
                else "not entered, so counted as zero; your broker may take some")  # fmt: skip


def fits_market(market: str, plan: Broker) -> None:
    if market == "US" and (plan.percent or plan.most is not None or plan.depository):
        raise CannotDo("for a US broker enter a fee for one share or for one order", "us_broker")
    if market != "US" and plan.per_share:
        raise CannotDo("a fee for one share does not fit an Indian trade", "us_broker")


def _fits_us(segment: Segment, typed: TypedRates | None) -> None:
    """A value that would be left out without a word is refused."""
    if segment not in ("delivery", "intraday"):
        raise CannotDo(
            "US futures and options have other fees, which are not known here", "us_fees"
        )
    if typed:
        raise CannotDo("these are Indian rates; enter the two US fees instead", "us_rates")


def price_step(
    ctx: Context, market: str, segment: Segment, price: Decimal, typed: Decimal | None,
    on: date | None = None,
) -> tuple[Decimal, list[str]]:  # fmt: skip
    """The smallest move of a price on the exchange, and what must be said about it."""
    if typed is not None:
        return typed, []
    if market == "US":
        return CENT, []
    if segment not in ("delivery", "intraday"):
        return USUAL_STEP, [f"{ASSUMED} Futures and options have steps of their own."]
    try:
        rule = ctx.data.rule(STEPS, on)
    except DataGap:
        return USUAL_STEP, [f"{ASSUMED} On NSE it depends on the price of the share."]
    try:
        step = next(Decimal(str(s)) for most, s in rule.value if most is None or price <= most)
    except (StopIteration, TypeError, ValueError, ArithmeticError):
        raise DataGap("bad_rule", f"the rule {STEPS} is not a list of prices and steps") from None
    checked = "" if rule.verified else ", which nobody has checked at the official page yet"
    return step, [f"The price step comes from the rule book{checked}."]


def _from_rules(
    ctx: Context, names: dict[str, str], on: date | None
) -> tuple[dict[str, float], list[str]]:
    rules = {field: ctx.data.rule(name, on) for field, name in names.items()}
    wrong = [r.name for r in rules.values() if isinstance(r.value, (bool, str, list))]
    if wrong:
        raise DataGap("bad_rule", f"the rule {wrong[0]} is not a number")
    open_ones = sorted(of_rule(r.name) for r in rules.values() if not r.verified)
    notes = ["Rates come from the dated rule book."]
    if open_ones:
        notes.append(f"Not yet checked at the official page: {'; '.join(open_ones)}.")
    return {field: rule.value for field, rule in rules.items()}, notes
