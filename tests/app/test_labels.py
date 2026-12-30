"""A right figure under a wrong name. From the use check of 25 December: "total interest" was the
total paid, and the number check let it pass."""

from __future__ import annotations

import pytest

from finbuzz.harness.labels import Known, wrong

PAYMENT = "5000000*(8.5/1200)*(1+8.5/1200)**240/((1+8.5/1200)**240-1)"
LOAN = (("Monthly payment", 43391.16), ("Total interest", 5413878.54), ("Total paid", 10413878.54))


def named(text: str, **known: tuple) -> list[str]:
    return [w.number.text for w in wrong(text, Known(**known))]


@pytest.mark.parametrize(
    "text",
    [
        "Total interest ₹1,04,13,879",
        "**Total interest:** ₹1,04,13,879",
        "| Total interest | ₹1,04,13,879 |",
        "The total interest over the loan is about ₹1,04,13,879.",
        "You pay ₹1,04,13,879 in total interest.",
        "The interest paid comes to ₹1.04 crore.",
        "The total interest you will pay is ₹1,04,13,879.",
        "Total interest over 20 years: ₹1,04,13,879",
        "Over 20 years the total interest works out to ₹1,04,13,879.",
        "Total interest amount: ₹1,04,13,879",
        "Total interest you'll pay: ₹1,04,13,879",
        "The interest component is ₹1,04,13,879.",
        "The interest adds up to ₹1,04,13,879 in all.",
    ],
)
def test_the_total_paid_is_not_the_interest(text: str) -> None:
    in_one = ((f"{PAYMENT}*240", "10413878.7878787879"),)
    in_two = ((PAYMENT, "43391.1616"), ("43391.1616 * 240", "10413878.784"))
    assert len(named(text, sums=in_one)) == len(named(text, sums=in_two)) == 1
    assert len(named(text, facts=LOAN)) == 1


@pytest.mark.parametrize(
    ("text", "sums"),
    [
        ("Total interest ₹54,13,878", ((f"{PAYMENT}*240-5000000", "5413878.1"),)),
        ("The interest is ₹24,000.", (("100000*8*3/100", "24000"),)),
        ("The interest is ₹24,000.", (("100000 * 8% * 3", "24000"),)),
        ("Interest: ₹25,971", (("100000*(1.08**3-1)", "25971.2"),)),
        ("The interest is ₹500 a month, total interest ₹6,000.", (("500*12", "6000"),)),
        ("Interest over 240 months. In all ₹1,04,13,878", (("43391.16*240", "10413878.4"),)),
        ("Total paid ₹1,04,13,878 at 8.5% interest", (("43391.16*240", "10413878.4"),)),
        (
            "You repay principal and interest of ₹1,04,13,878 in all.",
            (("43391.16*240", "10413878.4"),),
        ),
        ("Principal + interest = ₹1,04,13,878", (("43391.16*240", "10413878.4"),)),
        ("₹1,04,13,878 in interest and principal", (("43391.16*240", "10413878.4"),)),
        (
            "The interest is lower, so you pay ₹1,04,13,878 in all",
            (("43391.16*240", "10413878.4"),),
        ),
        ("Total interest ₹50,004", (("500000*10/1200", "4166.6667"), ("4167*12", "50004"))),
    ],
)
def test_right_names_pass(text: str, sums: tuple) -> None:
    assert named(text, sums=sums, words=("I pay 500 interest a month",)) == []


def test_what_a_service_named_keeps_its_name() -> None:
    right = "Payment ₹43,391.16, total interest ₹54,13,879, total paid ₹1,04,13,879"
    assert named(right, facts=LOAN) == []
    assert named("Principal ₹54,13,879", facts=LOAN) == ["₹54,13,879"]
    assert named("Total paid: ₹54,13,879", facts=LOAN) == ["₹54,13,879"]


def test_the_value_of_a_sip_is_not_its_profit() -> None:
    sip = (("Value at the end", 2240358.90), ("Money put in", 1200000), ("Growth", 1040358.90))
    assert named("Your profit: ₹22,40,359", facts=sip) == ["₹22,40,359"]
    assert named("Your profit: ₹10,40,359. It becomes ₹22,40,359", facts=sip) == []


def test_your_own_figure_is_not_doubted() -> None:
    assert named("Interest ₹12,000", words=("I paid 12000 interest",), facts=LOAN) == []
