"""The tax page: the figure, what it rests on, and how to settle what is open."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from functools import cached_property

from finbuzz.data.contracts import DataGap
from finbuzz.finance import tax
from finbuzz.finance.lots import VALUED
from finbuzz.finance.money import exact
from finbuzz.finance.tax import Settled
from finbuzz.services.kit import Answer, Fact, Table
from finbuzz.services.tax import tables
from finbuzz.services.tax.doubts import WORSE, Doubt
from finbuzz.services.tax.form import TaxInput
from finbuzz.services.tax.law import Law
from finbuzz.services.tax.paid import Found
from finbuzz.services.tax.person import Person
from finbuzz.services.tax.tables import money
from finbuzz.services.tax.years import Facts, Year
from finbuzz.services.words import show

SURCHARGE_FROM = 5_000_000


@dataclass(frozen=True)
class Page:
    given: TaxInput
    years: dict[int, Year]
    rests_on: dict[Doubt, str]
    facts: Facts
    law: Law
    person: Person
    paid: Found | None
    """Dividends from the price data. None: the person entered them."""
    unchecked: list[str]
    """Shares of which nobody knows a bonus or split."""
    today: date
    read: list[str]
    """What was noticed while reading the trades."""

    @cached_property
    def start(self) -> int:
        return max(self.years)

    @property
    def year(self) -> Year:
        return self.years[self.start]

    @property
    def settled(self) -> Settled:
        return self.year.settled

    @cached_property
    def dividends(self) -> Fraction:
        own = self.paid.total if self.paid else Fraction(self.given.dividends or 0)
        return own + self.year.deemed

    @cached_property
    def like_income(self) -> Fraction:
        return self.settled.like_income + self.dividends

    @cached_property
    def cess(self) -> Fraction | None:
        """In percent."""
        try:
            return Fraction(exact(self.law("tax.cess", tax.last_day(self.start))))  # type: ignore
        except DataGap:
            return None

    def total(self, settled: Settled) -> Fraction | None:
        """Tax and cess. Without a slab, only what has the same rate for everyone."""
        if self.cess is None:
            return None
        fixed = sum((x.left * x.rate / 100 for x in settled.lines if x.rate is not None),
                    Fraction(0))  # fmt: skip
        own = (settled.like_income + self.dividends) * (self.person.rate or 0) / 100
        return (fixed + own) * (1 + self.cess / 100)

    @cached_property
    def lower(self) -> Fraction | None:
        """With the other order of losses, when that is less."""
        one, other = self.total(self.settled), self.total(self.year.other)
        return other if one is not None and other < one else None

    # What is open

    @cached_property
    def refused(self) -> dict[str, str]:
        return {s: w for y in self.years.values() for s, w in y.refused.items()}

    @cached_property
    def open_2018(self) -> list[str]:
        return sorted({t.piece.symbol for t in self.year.taxed if t.gain.open})

    @cached_property
    def surcharge(self) -> bool:
        bands = self.law.quiet("tax.new_regime.surcharge", tax.last_day(self.start))
        least = bands[0][0] if bands else SURCHARGE_FROM  # type: ignore[index]
        gains = sum((x.left + x.free for x in self.settled.lines), Fraction(0))
        return Fraction(self.given.income or 0) + gains + self.dividends > least

    def open(self) -> list[tuple[str, str]]:
        """Why the figure may be another one: a code, and a sentence for the first lines."""
        own, paid = bool(self.like_income), self.paid
        found = [
            ("not_covered", self.refused, f"{_names(self.refused)} could not be counted"),
            ("facts_not_told", self.rests_on, self._rests()),
            ("value_2018_missing", self.open_2018, f"The gain on {_names(self.open_2018)} may be "
             "too high, because the price of 31 January 2018 is missing"),
            ("events_unclear", self.facts.book.open_points, "Not everything that companies did is "
             "clear; see below"),
            ("own_rate_missing", own and self.person.assumed, self.person.slab_says
             or "What is taxed at your own rate is not in it, because you did not enter the rate"),
            ("dividends_not_entered", paid and paid.total, "It counts "
             f"{show(money(paid.total), 'INR') if paid else ''} of dividends that the price data "
             "knows for your shares, because you entered none"),
            ("dividends_not_entered", paid and paid.unknown, "Dividends of "
             f"{_names(paid.unknown) if paid else ''} are not in it, because you entered none"),
            ("surcharge_not_counted", self.surcharge, "The surcharge on a high income comes on "
             "top"),
            ("residence_not_told", self.given.resident is None, ""),
            ("cess_missing", self.cess is None, ""),
            ("events_not_checked", self.unchecked, f"Nobody could say whether "
             f"{_names(self.unchecked)} had a bonus or a split"),
        ]  # fmt: skip
        return [(code, says) for code, is_open, says in found if is_open]

    def _rests(self) -> str:
        words = "; ".join(d.words(answer) for d, answer in self.rests_on.items())
        return f"It counts {words}. That is {WORSE}, until you say more"

    def headline(self) -> str:
        total, name = self.total(self.settled), tax.name_of(self.start)
        shown = self.paid is None or bool(self.dividends)
        first = (
            f"{'If you lived in India, the' if self.given.resident is None else 'The'} tax on your "
            f"gains{' and dividends' if shown else ''} in {name} is about "
            f"{show(money(total), 'INR')}"
        ) if total is not None else (
            f"The gains of {name} are worked out, but not the whole tax: the cess of that year is "
            "not in the rule book"
        )  # fmt: skip
        early = sorted({t.piece.symbol for t in self.year.taxed if t.note == "bond_early"}
                       - {d.about for d in self.rests_on})  # fmt: skip
        years = self.law.quiet("sgb.years", tax.last_day(self.start))
        more = [
            f"{_names(early)} was held for less than the {show(years)} years of a gold bond, so "
            "its gain is taxed"
        ] if early else []  # fmt: skip
        return ". ".join([first, *more, *(says for _, says in self.open() if says)]) + "."


def _names(of: object, most: int = 5) -> str:
    names = sorted(of or ())  # type: ignore[call-overload]
    more = f" and {len(names) - most} more" if len(names) > most else ""
    return ", ".join(names[:most]) + more


def answer(page: Page) -> Answer:
    open_, total = page.open(), page.total(page.settled)
    return Answer(
        headline=page.headline(), facts=_facts(page, total),
        tables=[t for t in (
            Table(title="No result for these", columns=["Symbol", "Why"],
                  rows=[[s, w] for s, w in sorted(page.refused.items())]),
            tables.sorts(page.settled), tables.lots(page.year), tables.losses(page.settled),
            tables.checklist(page.facts, page.year, page.today, bool(page.dividends), page.law),
            page.law.table(),
        ) if t.rows],
        notes=_notes(page), data=_data(page, total), status="partial" if open_ else "ok",
        reason_code=open_[0][0] if open_ else "",
        as_of=min(page.today, tax.last_day(page.start)),
    )  # fmt: skip


def _facts(page: Page, total: Fraction | None) -> list[Fact]:
    settled, rate = page.settled, page.person.rate
    own = None if page.like_income and rate is None else page.like_income * (rate or 0) / 100
    before_cess = page.year.fixed + (own or 0)
    free = sum((t.gain.amount for t in page.year.taxed if t.gain.free), Fraction(0))
    carried = sum((x.amount for x in settled.carried), Fraction(0))
    shown: list[tuple[str, Fraction | None, str]] = [
        ("Tax in all", total, "tax and cess, without surcharge, before what was already taken off"),
    ]
    if page.lower is not None:
        shown.append(("Tax with the other order of losses", page.lower,
                      "short losses against the gain with the highest rate"))  # fmt: skip
    if page.given.taken_off is not None and total is not None:
        left = total - Fraction(page.given.taken_off)
        shown.append(("Left to pay" if left >= 0 else "To get back", abs(left),
                      "tax in all - tax already taken off"))  # fmt: skip
    how = "sale - charges - cost, all lots, losses taken off"
    shown += [
        ("Short-term gains", _of(page.year, "short"), how),
        ("Long-term gains", _of(page.year, "long"), how),
        ("Free amount used", settled.free_used, ""),
        ("Tax at fixed rates", page.year.fixed, ""),
        ("Tax at your own rate", own, "gains taxed like income and dividends x "
         f"{'your rate' if not page.person.assumed else 'the highest slab'}"),
        ("Cess", None if page.cess is None else before_cess * page.cess / 100, ""),
        ("Losses to carry forward", carried, ""),
    ]  # fmt: skip
    if page.dividends:
        whence = "from the price data" if page.paid else "as entered"
        shown.append(("Dividends", page.dividends,
                      f"{whence}, and buybacks that count as dividends"))  # fmt: skip
    if free:
        shown.append(("Gains free of tax", free, "gold bonds that the RBI paid back"))
    return [Fact(label=n, value=None if v is None else money(v), unit="INR", how=h)
            for n, v, h in shown]  # fmt: skip


def _of(year: Year, term: str) -> Fraction:
    return sum((t.gain.amount for t in year.taxed if t.gain.term == term and not t.gain.free),
               Fraction(0))  # fmt: skip


def _notes(page: Page) -> list[str]:
    year, made = page.year, []
    made += [f"To settle it, {doubt.ask}." for doubt in page.rests_on]
    if page.lower is not None:
        made.append(
            f"The tax would be about {show(money(page.lower), 'INR')} if a short-term loss may "
            "lower a long-term gain before a short-term one. The law that we read does not say "
            "which comes first: ask your tax adviser which one you may choose."
        )
    made += _taken_off(page)
    if page.paid and not page.paid.total and not page.paid.unknown:
        made.append("You entered no dividends, and the price data knows no dividend of your shares "
                    "in this year.")  # fmt: skip
    made += [
        "Listed shares and equity funds count as sold on an exchange with transaction tax paid. "
        "Sales outside it are taxed differently and are not covered.",
        "Transaction tax may not lower a gain. If the charges in your file hold it and there is no "
        "column called stt, the gains here are a little too low.",
        "A short-term loss lowers short-term gains first, the ones with the highest rate before "
        "the others, and then long-term gains. The free amount goes to the dearer gains first.",
        "Not included: surcharge, the lower tax for people whose other income is below the "
        "tax-free amount, and futures and options, which are business income.",
    ]
    if any(t.gain.asset == "listed_bond" for t in year.taxed):
        made.append("A listed bond counts as one with a plain interest rate. If its interest hangs "
                    "on a market, such as an index, call it market_linked: it is taxed at your "
                    "own rate.")  # fmt: skip
    if page.facts.book.same_day:
        made.append("Shares bought and sold on one day are business income and are left out: "
                    f"{len(page.facts.book.same_day)} days.")  # fmt: skip
    if year.ignored:
        made.append(
            "A loss on shares bought shortly before a bonus does not count. It becomes the "
            "cost of the bonus shares and lowers their gain when you sell them."
        )
    if page.open_2018:
        made.append(f"The price of 31 January 2018 is missing for {_names(page.open_2018)}, so its "
                    "gain is an upper limit. Enter it.")  # fmt: skip
    if page.unchecked:
        made.append("Enter a bonus or split under Happened if there was one.")
    if any(t.piece.held_from <= VALUED for t in year.taxed):
        made.append("A looked-up price of 31 January 2018 is that of one source; the law takes the "
                    "highest on any exchange.")  # fmt: skip
    points = [f"{p[0].upper()}{p[1:]}." for p in page.facts.book.open_points]
    return [*page.law.notes(), *page.read, *made, *points]


def _taken_off(page: Page) -> list[str]:
    """What companies keep back for the tax office."""
    if not page.dividends:
        return []
    end = tax.last_day(page.start)
    try:
        part, above = (float(exact(page.law(f"tax.dividend_deducted{n}", end)))  # type: ignore
                       for n in ("", "_above"))  # fmt: skip
    except DataGap:
        return ["What companies took off your dividends before they paid is not known for this "
                "year. It counts towards the tax."]  # fmt: skip
    said = (f"A company that paid you more than {show(above, 'INR')} in the year has already taken "
            f"off {part:g}% of it. That counts towards the tax above.")  # fmt: skip
    if page.given.taken_off is None:
        said += " Enter it under Taken off to see what is left to pay."
    return [said]


def _data(page: Page, total: Fraction | None) -> dict:
    settled, year = page.settled, page.year
    return {
        "year": tax.name_of(page.start), "tax": None if total is None else money(total),
        "tax_with_other_order": None if page.lower is None else money(page.lower),
        "tax_at_fixed_rates": money(year.fixed), "short": money(_of(year, "short")),
        "long": money(_of(year, "long")), "free_used": money(settled.free_used),
        "like_income": money(settled.like_income), "dividends": money(page.dividends),
        "carried": [{"year": tax.name_of(x.year), "term": x.term, "amount": money(x.amount)}
                    for x in settled.carried],
        "refused": year.refused, "rests_on": [d.words(a) for d, a in page.rests_on.items()],
    }  # fmt: skip
