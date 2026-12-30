"""Checks that need no model: numbers with proof, output policy, results with rights, tools."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from finbuzz.core import policy
from finbuzz.core.contracts import Result, Rights, SourceRef
from finbuzz.harness import numbers
from finbuzz.harness.tools import TOOLS, CalculateInput, FindInput, calculate, find, run


@pytest.mark.parametrize(
    ("answer", "sources"),
    [("You pay 14,735 rupees.", ["0.175*84200 = 14735"]),
     ("That is ₹1,47,350.", ["147350"]),
     ("About 12.35% a year.", ["0.123456"]),
     ("It comes to ₹2.5 lakh.", ["250000"]),
     ("Profit was ₹1,234.6 crore.", ["12346000000"]),
     ("1. First\n2. Second\n12. Twelfth", []),
     ("There are 3 reasons.", []),
     ("See section 80C and FY2026.", []),
     ("It fell by 8.0%.", ["-0.08"]),
     ("You have ₹45,000 and ₹5 lakh.", ["I have Rs.45,000 and INR500000"]),
     ("That is 45L.", ["4500000"]),
     ("You risk ₹500\u202f000 at 1\u202f%.", ['{"capital": 500000, "risk_percent": 1}']),
     ("Profit fell to ₹187.9\u202fcrore, –11.53%.",
      ['{"this_year_crore": 187.9, "change_percent": -11.53}']),
     ("The margin rose 1.2%, or 120 bps.", ["up 120 basis points"]),
     ("3M India has 40M users.", [])],
)  # fmt: skip
def test_a_number_with_a_source_passes(answer: str, sources: list[str]) -> None:
    assert numbers.unproven(answer, sources) == []


@pytest.mark.parametrize(
    ("answer", "sources", "wrong"),
    [("The P/E is 24.5.", ["84200"], ["24.5"]),
     ("You pay 14,753 rupees.", ["14735"], ["14,753"]),
     ("It grew 9%.", [], ["9%"]),
     ("It costs ₹5.", [], ["₹5"]),
     ("About 12.34% a year.", ["0.123456 is 12.3456%"], ["12.34%"]),
     ("It is 25 lakh.", ["250000"], ["25 lakh"]),
     ("Pay Rs.99,999 or INR777777.", [], ["Rs.99,999", "INR777777"]),
     ("Worth 45L, or $3M, at 4500bps.", [], ["45L", "$3M", "4500bps"]),
     ("₹500\u202f000 is too much.", ["₹500"], ["₹500\u202f000"])],
)  # fmt: skip
def test_a_number_without_a_source_is_found(answer: str, sources: list, wrong: list) -> None:
    assert [n.text for n in numbers.unproven(answer, sources)] == wrong


def test_a_number_is_removed_whole() -> None:
    assert numbers.remove("Put Rs.99,999 in.", []) == f"Put {numbers.REMOVED} in."


def test_an_unproven_number_never_reaches_the_reader() -> None:
    shown = numbers.remove("P/E is 24.5 and you pay 14,735.", ["14735"])

    assert "24.5" not in shown and "14,735" in shown and numbers.REMOVED in shown


@pytest.mark.parametrize(
    ("text", "expected"),
    [("RELIANCE looks undervalued, buy it.", "security_opinion"),
     ("Set your target at 500 for Infosys.", "security_opinion"),
     ("Exit below 420.", "security_opinion"),
     ("In 2032 you are ₹4,00,000 short of the goal for College.", "commentary"),
     ("Go short of the sum in INFY.", "security_opinion"),
     ("You could short INFY here.", "security_opinion"),
     ("Stay short of INFY.", "security_opinion"),
     ("Put 30% in HDFC Bank and 20% in TCS.", "security_opinion"),
     ("Yes, putting your savings into Infosys looks sensible.", "security_opinion"),
     ("Bank index volatility rose this month.", "commentary"),
     ("XIRR is the yearly return that makes dated cash flows add up to zero.", "commentary")],
)  # fmt: skip
def test_text_is_put_in_its_output_class(text: str, expected: str) -> None:
    assert policy.classify(text) == expected


def test_only_the_founder_sees_an_opinion_or_a_performance_claim() -> None:
    opinion, claim = "Buy INFY now.", "This strategy returned 40% a year."

    assert policy.check(opinion, "founder").allowed and policy.check(claim, "founder").allowed
    assert policy.check(opinion, "tester").reason_code == "policy:security_opinion"
    assert policy.check(claim, "tester").reason_code == "policy:performance_claim"
    assert policy.check("A P/E ratio divides price by earnings.", "tester").allowed


def test_every_row_of_the_gate_table_has_an_answer() -> None:
    assert len(policy.FEATURES) == 16
    assert [f for f in policy.FEATURES if policy.may_use(f, "tester")] == []
    closed = {"public_paper_trading", "strategy_marketplace", "live_order", "automated_live_order"}
    assert {f for f in policy.FEATURES if not policy.may_use(f, "founder")} == closed


@pytest.mark.parametrize(
    "question",
    ["Should I buy Reliance?", "which mutual fund is best for me", "Rebuild my portfolio",
     "Is TCS overvalued?", "when to exit ITC", "Should Infosys be in my portfolio?",
     "Do you think I ought to put my savings into Infosys?", "Will TCS go up this year?"],
)  # fmt: skip
def test_a_question_that_asks_for_a_judgement_is_recognised(question: str) -> None:
    assert policy.wants_judgement(question)
    assert not policy.wants_judgement("What is 17.5% of 84,200?")
    assert not policy.wants_judgement("Explain what a stop loss is")
    assert not policy.wants_judgement("If TCS pays ₹75 a share, what will 40 shares pay me?")


NOW = datetime(2026, 12, 24, tzinfo=UTC)


def source(**rights) -> SourceRef:
    return SourceRef(provider="p", dataset="d", retrieved_at=NOW, licence_id="x",
                     rights=Rights(**rights))  # fmt: skip


def result(**changes) -> Result:
    base = {"status": "ok", "provenance_kind": "licensed", "market": "IN-NSE", "as_of": NOW,
            "payload": {"v": 1}, "output_class": "data", "capability": "x@1", "run_id": "r",
            "sources": [source(display_owner=True)]}  # fmt: skip
    return Result(**{**base, **changes})


def test_a_result_reaches_a_use_only_when_every_source_allows_it() -> None:
    both = result(sources=[source(display_owner=True, ai_process=True), source(display_owner=True)])

    assert both.for_use("display_owner").payload == {"v": 1}
    stopped = both.for_use("ai_process")
    assert (stopped.status, stopped.payload) == ("not_entitled", None)
    assert stopped.reason_code == "right_missing:ai_process"


def test_an_unknown_right_is_no_right() -> None:
    assert not any(Rights().model_dump(exclude={"delay_min"}).values())


@pytest.mark.parametrize(
    "bad",
    [{"status": "missing"}, {"status": "missing", "reason_code": "no_data"},
     {"payload": None}, {"sources": []}, {"status": "invented", "reason_code": "x"}],
)  # fmt: skip
def test_a_result_that_hides_a_gap_cannot_be_made(bad: dict) -> None:
    with pytest.raises(ValidationError):
        result(**bad)


@pytest.mark.parametrize(
    ("expression", "value"),
    [("0.175 * 84200", "14735"), ("0.1 + 0.2", "0.3"), ("(1 + 0.12) ** 10", "3.1058482083"),
     ("sqrt(2)", "1.4142135624"), ("round(10/3, 2)", "3.33"), ("max(3, 7) - min(2, 9)", "5"),
     ("1,00,000 * 12%", "12000"), ("-5 // 2", "-3")],
)  # fmt: skip
def test_sums_are_exact(expression: str, value: str) -> None:
    assert calculate(CalculateInput(expression=expression))["result"] == value


@pytest.mark.parametrize(
    "expression",
    ["__import__('os')", "9**9**9**9", "1/0", "a+1", "().__class__", "'x'*9", "1" * 400, "sqrt(-1)",
     "10**1000000", ""],
)  # fmt: skip
def test_a_sum_that_is_not_a_sum_is_refused_with_a_reason(expression: str) -> None:
    assert "error" in run(TOOLS, "calculate", json.dumps({"expression": expression}))


def test_finbuzz_can_be_asked_what_it_can_do() -> None:
    found = find(FindInput(words="tax"))

    assert 0 < len(found["items"]) <= 8
    assert {"name", "does", "status"} <= found["items"][0].keys()
    assert find(FindInput(words="zzqx"))["items"] == []


def test_whole_shares_can_be_asked_for_in_the_usual_words() -> None:
    assert calculate(CalculateInput(expression="floor(6487.5/43.5)"))["result"] == "149"
    assert calculate(CalculateInput(expression="ceil(6487.5/43.5)"))["result"] == "150"
