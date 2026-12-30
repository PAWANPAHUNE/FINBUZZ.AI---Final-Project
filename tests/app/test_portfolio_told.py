"""Short texts about a portfolio, where code puts in each figure with a numbered source."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from itertools import product

import pytest

from finbuzz.services.kit import Fact
from finbuzz.services.portfolio import health, returns
from finbuzz.services.portfolio.told import tell
from finbuzz.services.registry import all_capabilities
from finbuzz.services.reports import content, daily
from finbuzz.services.reports.hindi import Hindi

DAY = date(2026, 12, 24)
WORDS = [health.IN_WORDS, health.ALL_IN_WORDS, returns.IN_WORDS, daily.IN_WORDS]
FACTS = [
    Fact(label="Value today", value=Decimal("74352.45"), unit="INR", how="quantity x last price"),
    Fact(label="Largest holding", value=Decimal("44.77"), unit="%"),
    Fact(label="Gain on paper", value=Decimal("-617.30"), unit="INR"),
    Fact(label="Cash", value=None, unit="INR"),
]
WORTH = ("This portfolio is worth {}.", ["Value today"])


def test_each_figure_gets_its_number_and_a_source() -> None:
    text, sources = tell(DAY, FACTS, [WORTH, ("Its largest holding is {} of it.",
                                              ["Largest holding"])])  # fmt: skip

    assert [r[0] for r in text.rows] == [
        "This portfolio is worth ₹74,352.45 [1].",
        "Its largest holding is 44.77% [2] of it.",
    ]
    assert sources.rows == [
        [1, "Value today", "quantity x last price", "2026-12-24"],
        [2, "Largest holding", "taken from the result as it is", "2026-12-24"],
    ]


def test_a_sentence_without_its_figure_is_left_out() -> None:
    text, sources = tell(DAY, FACTS, [
        ("The cash in it is {}.", ["Cash"]),
        ("Its value less the money paid is {}.", ["Gain on paper"]),
    ])  # fmt: skip

    assert text.rows == [["Its value less the money paid is -₹617.30 [1]."]]
    assert len(sources.rows) == 1


def test_nothing_known_gives_no_text() -> None:
    assert tell(None, [], [WORTH]) == []


@pytest.mark.parametrize(
    ("words", "why"),
    [("The gain on paper is {}.", "which way it went"),
     ("The value less the money paid is {} lakh.", "states an amount")],
)  # fmt: skip
def test_words_that_do_not_fit_their_figure_are_an_error(words: str, why: str) -> None:
    with pytest.raises(ValueError, match=why):
        tell(DAY, FACTS, [(words, ["Gain on paper"])])


def test_a_report_takes_the_text_as_sentences() -> None:
    assert "In words" in content.IN_WORDS
    assert Hindi().known_label("In words")
    assert Hindi().known("This portfolio is worth {{1}} [{{2}}].")


PERCENT = {"Largest holding", "Yearly return on your money", "Time-weighted return"}


@pytest.mark.parametrize("sentences", WORDS)
def test_every_mix_of_known_and_unknown_figures_makes_a_text(sentences) -> None:
    labels = [at for _, needs in sentences for at in needs]
    for values in product((None, Decimal("5.10"), Decimal("-5.10"), 0), repeat=len(labels)):
        given = dict(zip(labels, values, strict=True))
        facts = [Fact(label=at, value=v, unit="%" if at in PERCENT else "INR")
                 for at, v in given.items()]  # fmt: skip
        whole = [needs for _, needs in sentences if all(given[at] is not None for at in needs)]
        made = tell(DAY, facts, sentences)
        assert len(made[0].rows if made else []) == len(whole)


def test_every_sentence_has_hindi_words() -> None:
    for words, needs in (s for sentences in WORDS for s in sentences):
        slots = [f"{{{{{2 * n + 1}}}}} [{{{{{2 * n + 2}}}}}]" for n in range(len(needs))]
        assert Hindi().known(words.format(*slots)), words


def test_every_title_of_a_portfolio_or_report_service_has_hindi_words() -> None:
    titles = [c.title for c in all_capabilities().values() if c.id.startswith("portfolio.")]
    assert len(titles) > 20
    assert [t for t in titles if not Hindi().known_label(t)] == []
