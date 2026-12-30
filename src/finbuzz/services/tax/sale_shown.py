"""The answer of "What is left if I sell": every figure as a fact, with what was assumed."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from fractions import Fraction

from finbuzz.finance.lots import ZERO
from finbuzz.services.kit import Answer, Fact, Table
from finbuzz.services.tax.law import title
from finbuzz.services.tax.person import Person
from finbuzz.services.tax.sale_costs import Costs, Order
from finbuzz.services.tax.sale_sums import LEAST, Ahead, Others, Taxed
from finbuzz.services.words import show

HIGH_INCOME, REBATE = "tax.new_regime.surcharge", "tax.new_regime.rebate_up_to"
CLOSED = 5
"""Saturday, counted from Monday as zero."""


@dataclass(frozen=True)
class Page:
    order: Order
    costs: Costs
    now: Taxed
    later: list[Taxed]
    law: Ahead
    own: Person
    others: Others
    today: date
    notes: list[str]
    long_day: date | None
    bought_how: str = ""


def money(value: Fraction) -> str:
    return show(round(float(value), 2), "INR")


def day(d: date) -> str:
    return f"{d:%d %b %Y}"


def answer(page: Page) -> Answer:
    now, order = page.now, page.order
    open_value = bool(now.gain.open)
    assumed = now.gain.rate is None and page.own.assumed and page.others.income is None
    code = "value_2018_missing" if open_value else "own_rate_missing" if assumed else ""
    return Answer(
        headline=_headline(page, assumed),
        facts=[*_facts(page), *_later_facts(page), *page.costs.facts],
        tables=[_sheet(page), *([_days(page)] if page.later else []), page.law.table()],
        notes=[*page.notes, *page.costs.notes, *_notes(page), *page.law.notes()],
        data={
            "gain": now.gain.amount, "term": now.gain.term, "tax": now.tax, "left": _left(page),
            "sold": order.sold, "bought": order.bought,
            "taxed_less_from": page.later[0].sold if page.later else None,
            "less": now.tax - page.later[0].tax if page.later else 0,
        },
        market="IN", as_of=page.today, status="partial" if code else "ok", reason_code=code,
    )  # fmt: skip


def _before(page: Page) -> Fraction:
    return Fraction((page.order.price - page.order.paid) * page.order.quantity)


def _charges(page: Page) -> Fraction:
    return Fraction(page.costs.buying + page.costs.selling + page.costs.stt)


def _left(page: Page) -> Fraction:
    """Of the gain, after charges and tax."""
    return _before(page) - _charges(page) - page.now.tax


def _headline(page: Page, assumed: bool) -> str:
    now, order = page.now, page.order
    term, amount = now.gain.term, now.gain.amount
    when = "" if order.sold == page.today else f" on {day(order.sold)}"
    if amount < 0:
        text = f"Sold{when}, this is a {term}-term loss of {money(-amount)}, so no tax is due on it"
        saved = f", and it lowers the tax on your other gains by {money(-now.tax)}"
        return f"{text}{saved if now.tax <= -LEAST else ''}." + _kept(now)
    rate = "like your other income" if now.gain.rate is None else f"at {_rate(now)}"
    first = "At most, a" if now.gain.open else "A"
    free = f", of which {money(now.free_used)} is free" if now.free_used > 0 else ""
    text = (f"{first} {term}-term gain of {money(amount)}{when}{free}, taxed {rate}: tax "
            f"{money(now.tax)}. After charges and tax {money(_left(page))} of it "
            f"{'is' if _left(page) >= 0 else 'are'} left.")  # fmt: skip
    if now.no_longer_waived >= LEAST:
        text += (f" {money(now.no_longer_waived)} of this tax is on your other income: this gain "
                 "ends the waiver (rebate) for it.")  # fmt: skip
    if assumed:
        text += f" {page.own.slab_says}."
    if now.gain.open:
        text += " The price of 31 January 2018 is missing, which may lower the gain."
    return text + _less(page)


def _rate(now: Taxed) -> str:
    return show(float(now.gain.rate or 0), "%").replace(".50%", ".5%")


def _kept(now: Taxed) -> str:
    if now.carried < LEAST:
        return ""
    return (f" {money(now.carried)} is carried forward to later years, if you file the return in "
            "time.")  # fmt: skip


def _less(page: Page) -> str:
    if not page.later:
        return ""
    first = page.later[0]
    return (f" From {day(first.sold)} the same sale is taxed {money(page.now.tax - first.tax)} "
            "less.")  # fmt: skip


def _facts(page: Page) -> list[Fact]:
    now, order = page.now, page.order
    kind = "long-term" if now.gain.term == "long" else "short-term"
    kind += " gain" if now.gain.amount >= 0 else " loss"
    rate = (f"like your other income, at {float(page.own.rate or 0):g}%" if page.others.rate
            is not None else "like your other income, by the slabs") if now.gain.rate is None else (
        _rate(now))  # fmt: skip
    free = [Fact(label="Free amount used", value=_round(now.free_used), unit="INR",
                 how="of the yearly free amount for long-term gains on shares")]  # fmt: skip
    covered = [Fact(label="Covered by the free part of a low income", unit="INR",
                    value=_round(now.unused), how="the first slab of the new regime, less your "
                    "other income")]  # fmt: skip
    waiver = [Fact(label="Of it, tax on your other income that was waived before", unit="INR",
                   value=_round(now.no_longer_waived), how="the rebate ends when the income of "
                   "the year with all gains is above its limit")]  # fmt: skip
    return [
        Fact(label="Kind", value=kind),
        Fact(label="Bought on", value=order.bought, how=page.bought_how),
        Fact(label="Held", value=(order.sold - order.bought).days, unit="days"),
        Fact(label="Paid for one", value=float(order.paid), unit="INR"),
        Fact(label="Sale price of one", value=float(order.price), unit="INR"),
        Fact(label="Price difference", value=_round(_before(page)), unit="INR",
             how="(sale price - price paid) x quantity"),
        Fact(label="Gain that counts for the tax", value=_round(now.gain.amount), unit="INR",
             how="sale less cost, less the charges without the transaction tax"),
        Fact(label="Rate", value=rate),
        *(free if now.free_used > 0 else []), *(covered if now.unused else []),
        Fact(label="Tax with cess", value=_round(now.tax), unit="INR",
             how="what this sale adds to the tax of the year"),
        *(waiver if now.no_longer_waived >= LEAST else []),
        Fact(label="Charges that lower the taxed gain", unit="INR",
             value=float(page.costs.buying + page.costs.selling)),
        Fact(label="Transaction tax (STT), which does not lower it", unit="INR",
             value=float(page.costs.stt)),
        Fact(label="Left of the gain after charges and tax", value=_round(_left(page)), unit="INR"),
        Fact(label="Money in hand after the sale and its tax", unit="INR",
             value=_round(Fraction(order.price * order.quantity) - Fraction(page.costs.selling)
                          - _tax_when_sold(page) - now.tax)),
    ]  # fmt: skip


def _tax_when_sold(page: Page) -> Fraction:
    """The transaction tax of the sale alone, which the buyer's side is not part of."""
    return Fraction(page.costs.stt_sold)


def _round(value: Fraction) -> float:
    return round(float(value), 2)


def _later_facts(page: Page) -> list[Fact]:
    if page.now.tax < LEAST:
        return []
    if not page.later:
        return [Fact(label="Taxed less from", value="no later day, by the rules of today")]
    made = []
    for number, then in enumerate(page.later):
        more = " (even less)" if number else ""
        made += [
            Fact(label=f"Taxed less from{more}", value=then.sold, how=_why(page, then)),
            Fact(label=f"Less tax then{more}", value=_round(page.now.tax - then.tax), unit="INR",
                 how="the same sale at the same price"),
        ]  # fmt: skip
    return made


def _why(page: Page, then: Taxed) -> str:
    longer = then.gain.term == "long" and page.now.gain.term == "short"
    fresh = then.sold.month == 4 and then.sold.day == 1
    said = ["it is long-term then"] if longer else []
    said += ["a new financial year has begun"] if fresh else []
    return " and ".join(said)


def _sheet(page: Page) -> Table:
    order, costs, now = page.order, page.costs, page.now
    out, into = order.price * order.quantity, order.paid * order.quantity
    rows = [
        ["Sale", float(out)], ["Paid when you bought", -float(into)],
        ["Charges of buying, without transaction tax", -float(costs.buying)],
        ["Charges of selling, without transaction tax", -float(costs.selling)],
        ["Transaction tax (STT)", -float(costs.stt)], ["Income tax with cess", -_round(now.tax)],
        ["Left", _round(_left(page))],
    ]  # fmt: skip
    return Table(title="From the sale to what is left", columns=["Step", "Amount"],
                 units=["", "INR"], rows=rows)  # fmt: skip


def _days(page: Page) -> Table:
    now = page.now
    rows = [[then.sold, f"{then.sold:%A}", f"{then.gain.term}-term", _round(then.tax),
             _round(now.tax - then.tax)] for then in [now, *page.later]]  # fmt: skip
    return Table(title="The same sale at the same price on another day", rows=rows,
                 columns=["From", "Weekday", "Kind", "Tax with cess", "Less than on your day"],
                 units=["", "", "", "INR", "INR"])  # fmt: skip


def _notes(page: Page) -> list[str]:
    now, order, law = page.now, page.order, page.law
    said = []
    if law.stood_in and (page.later or order.sold > page.today):
        names = ", ".join(sorted(title(n) for n in law.stood_in))
        said.append(f"The rules of that later year are not made yet. Today's count for: {names}.")
    if page.later:
        said.append("The price may move more until then than the tax it saves. In a new financial "
                    "year no other gains are counted.")  # fmt: skip
    if now.gain.amount < 0 and page.long_day:
        said.append(f"Sold before {day(page.long_day)} it is a short-term loss, which may lower "
                    "every gain on shares. From then on only long-term gains.")  # fmt: skip
    if order.sold.weekday() >= CLOSED and order.kind in ("share", "gold_etf", "trust"):
        said.append(f"{day(order.sold)} is a {order.sold:%A}, when the exchange is usually closed.")
    if page.own.resident is None:
        said.append("The tax is that of a person living in India. Say if you do not.")
    if page.others.income is None and now.gain.rate is not None and now.tax >= LEAST:
        said.append("If your other income is low, a part of the gain may be free. Enter it to see.")
    return [*said, *_income_notes(page)]


def _income_notes(page: Page) -> list[str]:
    """What a high or a border income changes beside this sum."""
    law, on = page.law, page.order.sold
    said = []
    first = law.quiet(HIGH_INCOME, on) or law.quiet(HIGH_INCOME, law.today)
    limit = Fraction(first[0][0]) if first else None  # type: ignore[index]
    whole = (page.others.income or ZERO) + max(page.now.gain.amount, ZERO) + max(
        page.others.short + page.others.long, ZERO
    )  # fmt: skip
    if limit and whole > limit:
        said.append(f"Your income of the year is above {money(limit)}, so a surcharge on the tax "
                    "comes on top. It is not counted here.")  # fmt: skip
    free = law.quiet(REBATE, on) or law.quiet(REBATE, law.today)
    if page.others.income is not None and page.others.rate is not None and free:
        edge = Fraction(free)  # type: ignore[arg-type]
        if page.others.income <= edge < whole:
            said.append(f"With this gain your whole income is above {money(edge)}. Then the tax on "
                        "your other income is no longer waived. That is not counted, because you "
                        "entered your slab yourself.")  # fmt: skip
    return said
