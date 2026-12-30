"""The two facts about a person that every tax sum needs: the highest slab and where they live.
Without the slab the highest one counts, and every page that uses it says so in its first lines."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from fractions import Fraction

from pydantic import Field

from finbuzz.finance.money import exact
from finbuzz.services.tax.law import Law

ABROAD = (
    "Tax is not worked out for people living abroad: other rules hold for them, which are not in "
    "the rule book."
)


def top_rate_field() -> object:
    return Field(
        None, description="The rate of your highest slab in percent, such as 30. Empty: the "
        "highest there is counts"
    )  # fmt: skip


def resident_field() -> object:
    return Field(
        None, description="Do you live in India for tax? Other rules hold for people living "
        "abroad, and they are not covered"
    )  # fmt: skip


@dataclass(frozen=True)
class Person:
    rate: Fraction | None
    """The slab in percent. None: living abroad, or a year without slabs in the rule book."""
    assumed: bool
    resident: bool | None

    @property
    def slab_says(self) -> str:
        if not self.assumed or self.rate is None:
            return ""
        return f"It counts {float(self.rate):g}%, the highest slab, because you did not enter yours"

    def says(self) -> str:
        """Sentences for the first lines of a result, each with a space in front."""
        said = [self.slab_says] if self.slab_says else []
        if self.resident is None and self.rate is not None:
            said.append("The tax is that of someone living in India; say whether you do")
        return "".join(f" {s}." for s in said)

    @property
    def code(self) -> str:
        """Why a figure after tax is not the last word."""
        if self.resident is False:
            return "not_resident"
        if self.assumed:
            return "own_rate_missing"
        return "" if self.resident else "residence_not_told"


def person(law: Law, top_rate: object, resident: bool | None, on: date) -> Person:
    if resident is False:
        return Person(None, False, False)
    if top_rate is not None:
        return Person(Fraction(exact(top_rate)), False, resident)  # type: ignore[arg-type]
    bands = law.quiet("tax.new_regime.slabs", on)
    highest = Fraction(exact(max(rate for _, rate in bands))) if bands else None  # type: ignore
    return Person(highest, True, resident)


def with_cess(law: Law, percent: Fraction, on: date) -> Fraction:
    """This rate and the cess on it, as a part of one."""
    return percent / 100 * (1 + Fraction(exact(law("tax.cess", on))) / 100)  # type: ignore[arg-type]
