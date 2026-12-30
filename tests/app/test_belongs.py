"""A figure said of the wrong company or period, and a quote that nobody wrote."""

from __future__ import annotations

import pytest

from finbuzz.harness.belongs import Fact, Known, misquoted, withheld, wrong

NOTES = (
    "Alpha Motors sold goods for 1,200 crore in FY2025 and for 1,000 crore in FY2024. "
    "Beta Foods sold goods for 900 crore in FY2025. What do you think of the two?"
)


def why(answer: str, *texts: str, facts: tuple = ()) -> list[str]:
    return [str(w) for w in wrong(answer, Known(texts=texts or (NOTES,), facts=facts))]


@pytest.mark.parametrize("answer", [
    "Alpha Motors sold goods for 1,200 crore in FY2025.",
    "Beta Foods made 900 crore in FY2025, and Alpha Motors made 1,200 crore.",
    "Sales of Alpha Motors rose from 1,000 crore in FY2024 to 1,200 crore in FY2025.",
    "In the year ended 31 March 2025 Beta Foods sold for 900 crore.",
    "Alpha Motors did well. It sold goods for 1,200 crore in 2025.",
    # Nobody is named, or both are: nothing is said against it.
    "The larger one sold for 1,200 crore.",
    "Alpha Motors and Beta Foods sold for 1,200 crore and 900 crore.",
    "Between FY2024 and FY2025 sales rose from 1,000 crore to 1,200 crore.",
])  # fmt: skip
def test_what_fits_is_left_alone(answer: str) -> None:
    assert why(answer) == []


@pytest.mark.parametrize(("answer", "says"), [
    ("Beta Foods sold goods for 1,200 crore in FY2025.", "1,200 crore (this is said of Alpha"),
    ("Alpha Motors is larger. It has 900 crore.", "900 crore (this is said of Beta Foods"),
    ("Alpha Motors sold goods for 1,200 crore in FY2024.", "1,200 crore (this is said of FY2025"),
    ("Sales of Alpha Motors rose from 1,200 crore in FY2024 to 1,000 crore in FY2025.",
     "1,200 crore (this is said of FY2025"),
    ("Alpha Motors made 900 crore and Beta Foods made 1,200 crore.", "900 crore (this is said of"),
    ("Alpha Motors sold for 1,200 crore in Q1 FY2025.", "1,200 crore (this is said of FY2025"),
])  # fmt: skip
def test_a_right_figure_of_somebody_else_is_named(answer: str, says: str) -> None:
    assert why(answer)[0].startswith(says)


def test_the_symbol_and_the_name_are_one_company() -> None:
    told = "I read that INFY has a price on profit of 28.4 and TCS has 31.2."
    assert why("Infosys has a price on profit of 28.4.", told) == []
    assert why("Tata Consultancy Services has a price on profit of 31.2.", told) == []
    assert why("Infosys has a price on profit of 31.2.", told)
    assert why("SBI has 21.5.", "State Bank of India has 21.5.") == []


@pytest.mark.parametrize(("question", "answer"), [
    ("My rent is 20,000 and my EMI is 43,391.", "Rent and EMI together are 63,391, and 43,391."),
    ("Inflation is 6% and gold gave 12%.", "Gold rose 12%. Inflation is 6%."),
    ("I pay 20,000 a month in 2026.", "In 2027 you still pay 20,000 a month."),
    ("My SIP is 5,000 in HDFC Bank.", "EMI is 5,000."),
])  # fmt: skip
def test_household_sums_are_not_companies(question: str, answer: str) -> None:
    assert [w for w in why(answer, question) if "Rent" in w or "Gold" in w or "EMI" in w] == []


def test_a_figure_that_a_sum_gave_too_is_not_judged() -> None:
    held = Known(texts=(NOTES,), free=('{"result": "1200"}',))
    assert wrong("Beta Foods would reach 1,200 crore.", held) == []


def test_a_fact_of_a_service_belongs_to_the_share_it_was_asked_for() -> None:
    facts = (
        Fact("Price on profit 28.4", ("INFY", "Infosys Limited")),
        Fact("Price on profit 31.2", ("TCS",)),
        Fact("Sales | FY2024: 1000", ("TCS",)), Fact("Sales | FY2025: 1200", ("TCS",)),
    )  # fmt: skip
    assert why("Infosys stands at 28.4 and TCS at 31.2.", facts=facts) == []
    assert why("INFY stands at 31.2.", facts=facts) == ["31.2 (this is said of TCS, not of INFY)"]
    assert why("TCS had sales of 1000 in FY2025.", facts=facts)[0].startswith("1000 (this is said")


def test_a_share_that_no_result_is_about_is_not_judged_by_results_alone() -> None:
    """A name that the services never gave may be another way to write the same company."""
    assert why("The bank stands at 28.4.", "Tell me.", facts=(Fact("P/E 28.4", ("SBIN",)),)) == []


def test_a_quote_must_stand_somewhere() -> None:
    page = 'The report says "our largest customer accounted for 38% of revenue" on page 12.'
    good = 'The report says "largest customer accounted for 38% of revenue".'
    bad = 'The report says "largest customer accounted for 83% of revenue".'
    assert misquoted(good, [page]) == []
    [one] = misquoted(bad, [page])
    assert bad[one.start : one.end] == '"largest customer accounted for 83% of revenue"'
    assert withheld(bad, [one]) == "The report says [quote without proof removed]."


def test_a_phrase_in_quotes_is_no_quote_of_somebody() -> None:
    assert misquoted('This is what people call "buy low and sell high now".', []) == []
    assert misquoted('SEBI writes "never promise a fixed return to anybody".', [])


def test_a_figure_inside_a_withheld_quote_goes_once() -> None:
    text = 'The filing states "profit was 500 crore in that year", and 700 is mine.'
    [quote] = misquoted(text, [])
    numbers = wrong(text, Known(texts=("nothing",)))
    assert withheld(text, [quote, *(w.number for w in numbers)]).count("removed]") == 1
