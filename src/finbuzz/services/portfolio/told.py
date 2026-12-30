"""A short text about a portfolio. The template names facts of the answer, and code puts them in.

No word of the user comes in here: a name such as "Rise 500" could look like a figure. So a text
that is refused or marked is always a mistake in the template, and an error.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date
from decimal import Decimal

from finbuzz.harness.figures import Figures
from finbuzz.harness.proof_known import Known
from finbuzz.services.kit import Fact, Table

AS_IS = "taken from the result as it is"
TITLE = "In words"
SOURCES = "Where each figure comes from"

Sentence = tuple[str, Sequence[str]]
"""Words with {} where a figure belongs, and the labels of the facts in the same order."""


def tell(day: date | None, facts: Iterable[Fact], sentences: Iterable[Sentence]) -> list[Table]:
    """The text and its sources as two tables. A sentence with an unknown fact is left out."""
    known = {f.label: _known(f, day) for f in facts if _is_number(f.value)}
    whole = [(words, [known[at] for at in labels]) for words, labels in sentences
             if all(at in known for at in labels)]  # fmt: skip
    if not whole:
        return []
    figures = Figures(k for _, held in whole for k in held)
    filled = figures.fill(
        "\n".join(words.format(*(figures.place(k) for k in held)) for words, held in whole)
    )
    if filled.marks:
        raise ValueError(f"the words do not fit their figures: {filled.marks}")
    return [
        Table(title=TITLE, columns=[TITLE], rows=[[line] for line in filled.text.split("\n")]),
        Table(
            title=SOURCES, columns=["No.", "Figure", "How it was worked out", "Prices of"],
            rows=[[s.number, s.known.called, s.known.place, s.known.period]
                  for s in filled.sources],
        ),
    ]  # fmt: skip


def _is_number(value: object) -> bool:
    return isinstance(value, Decimal | float | int) and not isinstance(value, bool)


def _known(fact: Fact, day: date | None) -> Known:
    percent = fact.unit == "%"
    return Known(
        company="your portfolios", metric=fact.label, called=fact.label,
        period=str(day) if day else "none", unit="%" if percent else "",
        currency="" if percent else fact.unit, value=Decimal(str(fact.value)), document=TITLE,
        place=fact.how or AS_IS,
    )  # fmt: skip
