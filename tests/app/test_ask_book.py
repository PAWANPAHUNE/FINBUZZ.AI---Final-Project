"""Ask may look into the dated rule book, work out a sale after tax and the cost of a trade."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest

from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.harness import runs, tools
from finbuzz.models.contracts import ToolCall
from finbuzz.services import saving

from .fakes import Fake, Reply
from .test_ask import go

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=saving.ZONES["IN"])


@pytest.fixture(autouse=True)
def _today():
    with saving.at_evening(NOW):
        yield


def use(name: str, **given) -> Reply:
    return Reply(tool_calls=(ToolCall(id="c1", name=name, arguments=json.dumps(given)),))


def told(name: str, **given) -> dict:
    return tools.run(tools.TOOLS, name, json.dumps(given))


def test_a_rule_is_found_with_its_day_its_page_and_its_figures() -> None:
    found = told("market_rule", question="capital gains tax")
    assert found["answer"].startswith("On 26 Dec 2026: Shares and equity funds")
    for part in ("20%", "12.5%", "₹1,25,000"):
        assert part in found["answer"]
    assert "www.indiabudget.gov.in" in found["pages"]


def test_the_market_tomorrow_is_known_without_prices() -> None:
    said = told("market_rule", question="is the market open tomorrow")["answer"]
    assert "it is a weekend" in said and "Monday, 28 Dec 2026" in said


def test_what_the_book_does_not_hold_is_said_and_is_no_error() -> None:
    found = told("market_rule", question="stamp duty on flat in pune")
    assert "has nothing about" in found["not_known"] and "answer" not in found
    assert "not looked up here" not in str(found)


def test_a_sale_and_the_cost_of_a_trade() -> None:
    sale = told("sale_after_tax", quantity=100, paid=1500, change_percent=10, after_months=11,
                resident=True)  # fmt: skip
    assert "Tax with cess: ₹3,112.01" in " ".join(sale["facts"])
    assert "Taxed less from: 2027-12-27" in " ".join(sale["facts"])
    cost = told("trade_cost", price=1500, quantity=100, exit_price=1600)
    said = " ".join(cost["facts"])
    assert "All charges: ₹348.23" in said and "not entered, so counted as zero" in said
    assert "All charges: ₹395.43" in " ".join(
        told("trade_cost", price=1500, quantity=100, exit_price=1600, brokerage=20)["facts"]
    )


def test_figures_of_the_rule_book_are_proof_and_others_are_not(db: Database, founder: User) -> None:
    question = "Up to how much are long-term gains free?"
    right = "Up to ₹1,25,000 a year is free, above it 12.5%, on 26 Dec 2026."
    run = go(db, founder, question, Fake(use("market_rule", question=question), right), Fake("no"))
    assert run["result"]["payload"]["text"] == right
    assert run["result"]["payload"]["removed"] == 0
    wrong = "Up to ₹1,75,000 a year is free."
    run = go(db, founder, question, Fake(use("market_rule", question=question), wrong), Fake("no"))
    assert "1,75,000" not in run["result"]["payload"]["text"]


def test_a_figure_from_the_book_in_a_sum_is_no_assumption(db: Database, founder: User) -> None:
    calculate = use("calculate", expression="200000 * 12.5%")
    groq = Fake(use("market_rule", question="ltcg tax"), calculate, "It is ₹25,000.")
    run = go(db, founder, "What is the long-term rate of 200000 rupees?", groq, Fake("no"))
    assert run["result"]["payload"]["assumed"] == []


def test_the_record_is_checked_as_of_the_day_it_was_made(db: Database, founder: User) -> None:
    """The same question tomorrow has another answer; the old record is still right."""
    groq = Fake(use("market_rule", question="is the market open tomorrow"), "It is closed.")
    run = go(db, founder, "Is the market open tomorrow?", groq, Fake("no"))
    with saving.at_evening(NOW + timedelta(1)):
        assert "Monday" in told("market_rule", question="is the market open tomorrow")["answer"]
        assert runs.replay(run) == {"same": True, "differences": []}


def test_no_tool_reads_what_a_person_saved() -> None:
    found = told("sale_after_tax", quantity=1, paid=100, portfolio="Main")
    assert "portfolio" in found["error"]
    assert (
        "enter the price"
        in told("sale_after_tax", quantity=1, paid=10, after_months=2)["not_known"]
    )


def test_a_quantity_a_price_and_a_day_that_the_model_made_up_are_named(
    db: Database, founder: User
) -> None:
    sale = use("sale_after_tax", quantity=250, paid=812, bought="2025-03-03", price=1377)
    question = "How much tax if I sell my INFY shares?"
    run = go(db, founder, question, Fake(sale, "It is a long-term gain."), Fake("no"))
    assert run["result"]["payload"]["assumed"] == ["3 March 2025", "250", "812", "1377"]


def test_figures_the_person_named_are_not_called_made_up(db: Database, founder: User) -> None:
    sale = use("sale_after_tax", quantity=250, paid=812, bought="2025-03-03", price=1377)
    question = "Tax if I sell 250 INFY bought at 812 on 3 March 2025 for 1,377 each?"
    run = go(db, founder, question, Fake(sale, "It is a long-term gain."), Fake("no"))
    assert run["result"]["payload"]["assumed"] == []


def test_a_model_is_told_which_value_is_missing() -> None:
    found = told("sale_after_tax", quantity=10, paid=100, price=120)
    assert found["not_known"].startswith("enter the day you bought")


def test_no_caution_of_a_sale_is_cut_off() -> None:
    found = told("sale_after_tax", quantity=100, paid=1000, bought="2024-12-10",
                 sold="2025-06-10", price=4000, income=1100000, other_long=125000)  # fmt: skip
    said = " ".join([*found["facts"], *found["notes"]])
    for part in ("For review by a tax professional", "Not yet checked", "epository"):
        assert part in said
    assert "tax on your other income that was waived before" in said
