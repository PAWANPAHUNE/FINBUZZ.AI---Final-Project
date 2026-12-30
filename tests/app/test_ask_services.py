"""A question uses what Finbuzz has: rules, prices and the person's own notes."""

from __future__ import annotations

import html
from datetime import date

import pytest

from finbuzz.core import policy
from finbuzz.data.contracts import Bar, Bars
from finbuzz.data.engine import open_data
from finbuzz.harness import labels, numbers, runs
from finbuzz.memory import Space, remember
from finbuzz.services.sums import SipInput, sip

from .fake_data import ALL_RIGHTS
from .fakes import Fake
from .gym_help import call, go_on, text, use
from .memory_help import home  # noqa: F401
from .test_pages_work import ORIGIN, me  # noqa: F401
from .test_services import OneBar

STT = "If I sell shares worth ₹2,00,000 from delivery, how much STT do I pay?"


def ask(browser, question: str, **more: str) -> str:
    reply = browser.post("/ask", data={"question": question, **more}, headers=ORIGIN)
    assert reply.status_code == 303, reply.text
    return reply.headers["location"]


def answered(browser, db, user, question: str, *said, data=None) -> tuple[dict, str, Fake]:
    where, groq = ask(browser, question), Fake(*said)
    run = go_on(db, user, where.rsplit("/", 1)[1], groq, data=data)
    return run, html.unescape(browser.get(where).text), groq


# Which way a question goes


def test_a_question_may_use_the_services_unless_you_say_otherwise(asha, me, db) -> None:  # noqa: F811
    def made(**more) -> dict:
        return runs.read(db, me, ask(asha, "What is a bond?", **more).rsplit("/", 1)[1])

    assert (made()["kind"], made()["input"]["given"]["engine"]) == ("gym", "groq")
    assert made(deep="on")["input"]["given"]["engine"] == "claude"
    assert made(plain="on")["kind"] == "ask"
    page = asha.get("/ask").text
    assert "no prices" not in page and "looks things up" in page


def test_a_program_asks_the_same_way(asha, me, db) -> None:  # noqa: F811
    for more, kind in (({}, "gym"), ({"plain": True}, "ask")):
        reply = asha.post("/api/runs", json={"question": "What is a bond?", **more}, headers=ORIGIN)
        assert reply.status_code == 201 and runs.read(db, me, reply.json()["id"])["kind"] == kind
    empty = asha.post("/api/runs", json={"question": " "}, headers=ORIGIN)
    assert empty.status_code == 422


def test_a_short_or_empty_question_is_refused_in_plain_words(asha) -> None:
    for question in ("", "  ", "x"):
        reply = asha.post("/ask", data={"question": question}, headers=ORIGIN)
        assert reply.status_code == 422 and "should have" not in reply.text, question


def test_an_answer_without_services_says_that_nothing_was_looked_up(asha, me, db) -> None:  # noqa: F811
    from .test_pages_work import answer

    where = ask(asha, "What is a bond?", plain="on")
    answer(db, me, where, Fake("A loan."), Fake("no"))
    assert "Nothing was looked up for this answer" in asha.get(where).text


# What it finds there


def test_the_rate_of_a_tax_comes_from_the_rule_book(asha, me, db) -> None:  # noqa: F811
    run, page, _ = answered(
        asha, db, me, STT,
        call(use("data.rule", question="stt.delivery.sell", on="2026-12-01")),
        call(("calculate", {"expression": "200000 * 0.1%"})),
        "You pay ₹200, which is 0.1% [r1].", data=open_data(db, me.tenant_id),
    )  # fmt: skip
    assert text(run) == "You pay ₹200, which is 0.1% [r1]."
    assert "₹200" in page and "Market rule on a day" in page and "Sources: " in page


def test_a_price_is_looked_up_and_not_said_to_be_missing(asha, me, db) -> None:  # noqa: F811
    class Prices(OneBar):
        def bars(self, symbol, start, end=None, **more):
            made = super().bars(symbol, start, end, **more)
            day = Bar(day=date(2026, 12, 23), open=1100, high=1110, low=1090, close=1106, volume=9)
            return Bars(**{**made.model_dump(), "rows": (day,), "notes": ()})

    run, page, _ = answered(
        asha, db, me, "What did INFY close at on 23 December 2026?",
        call(use("data.prices", symbol="INFY", end="2026-12-23")), "It closed at ₹1,106 [r1].",
        data=Prices(ALL_RIGHTS),
    )  # fmt: skip
    assert "₹1,106" in text(run) and "INFY closed at ₹1,106" in page


@pytest.mark.usefixtures("home")
def test_notes_that_disagree_are_named_to_the_model_and_to_me(asha, me, db) -> None:  # noqa: F811
    space = Space(db, me.tenant_id)
    for part in ("1%", "1.5%"):
        remember(space, "user", f"I risk at most {part} of my account on one trade", origin="you")
    remember(space, "user", "After a loss I risk 0.5% on one trade", origin="you")
    run, page, groq = answered(
        asha, db, me, "How much may I risk on one trade with 5 lakh?",
        call(("calculate", {"expression": "500000 * 1%"})),
        "₹5,000 by one note, but your notes differ: 1% and 1.5%.",
    )  # fmt: skip
    sent = str(groq.seen[0][1].messages)
    assert sent.count("contradicts this one") == 2
    assert "From your notes" in page and "Some of your notes do not agree" in page
    for part in ("at most 1% of", "at most 1.5% of", "risk 0.5% on"):
        assert part in page, part
    assert "1.5%" in text(run)


# Assumptions, and the language of the question


def test_a_sip_names_what_it_assumes() -> None:
    values = {"monthly": 10000, "yearly_return": 12, "months": 120}
    start = sip(None, SipInput(**values))
    assert "₹22,40,359" in start.headline
    assert "Paid at the start of each month" in start.notes[0]
    assert "12% is what one year gives" in start.notes[0]
    end = sip(None, SipInput(**values, when="end", rate_kind="nominal")).notes[0]
    assert "Paid at the end of each month" in end and "1% each month" in end


def test_the_model_is_told_to_answer_in_the_language_of_the_question(asha, me, db) -> None:  # noqa: F811
    run, page, groq = answered(
        asha, db, me, "Do lakh ke shares bechne par kitna STT lagega?",
        call(("calculate", {"expression": "200000 * 0.1%"})), "Aapko ₹200 STT dena hoga.",
    )  # fmt: skip
    assert "language" in groq.seen[0][1].system
    assert text(run) == "Aapko ₹200 STT dena hoga."
    assert "only in English" in page, "the check of names cannot read this, so it says so"
    run, page, _ = answered(asha, db, me, "What is a bond?", "A bond is a loan to a company.")
    assert "only in English" not in page


@pytest.mark.parametrize(
    ("said", "other"),
    [("Aapko ₹200 STT dena hoga.", True), ("आपको ₹200 देना होगा", True), ("It is ₹200.", False),
     ("Your SIP pays in a month and the total is ₹200", False), ("₹200", False),
     ("The β of the fund is 1.2", False), ("The main fund is HDFC Flexi Cap", False)],
)  # fmt: skip
def test_which_text_is_not_english(said, other) -> None:
    assert labels.is_other_language(said) is other


def test_a_hindi_scale_makes_a_figure_of_a_small_number() -> None:
    for said in ("Aapko 7 hazaar milenge", "7 hazar", "7 karod", "₹7 करोड़", "5 sau rupaye"):
        assert [n.text for n in numbers.unproven(said, ["200"])], said
    assert not numbers.unproven("Aapko 7 hazaar milenge", ["7000"])


@pytest.mark.parametrize(
    "question",
    ["Kya mujhe INFY kharidna chahiye?", "क्या मुझे INFY खरीदना चाहिए?", "Kaunsa share accha hai?",
     "कौन सा शेयर अच्छा है?", "INFY lena sahi hai kya?", "TCS bech doon kya?",
     "Nifty badhega ya girega?", "SIP kis fund mein karun?"],
)  # fmt: skip
def test_asking_for_a_judgement_in_hindi_goes_to_claude(question) -> None:
    assert policy.wants_judgement(question)


@pytest.mark.parametrize(
    "said", ["INFY kharid lo.", "INFY खरीदें।", "TCS ko abhi bech dijiye", "इसमें निवेश करना चाहिए",
             "Yeh share kharidna chahiye", "INFY accha share hai"],
)  # fmt: skip
def test_advice_in_hindi_is_an_opinion(said) -> None:
    assert policy.classify(said) == "security_opinion"


@pytest.mark.parametrize(
    "said",
    ["Share bechne par 0.1% STT lagta hai", "Do lakh ke share bechne par kitna STT lagega?",
     "शेयर बेचने पर 0.1% STT लगता है", "50 lakh ke home loan ki EMI kitni hogi?",
     "Mera risk rule kya hai?", "Kharidne ka din kab tha?", "SIP mein har mahine paisa lagta hai"],
)  # fmt: skip
def test_a_plain_question_in_hindi_is_no_judgement(said) -> None:
    assert not policy.wants_judgement(said) and policy.classify(said) == "commentary"
