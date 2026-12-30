"""Rare states of everyday questions: a week, a month, a festival abroad, a day that moves, words
that were not used, and questions that only sound like a rule. All asked on Saturday,
26 December 2026.
"""

# ruff: noqa: F811
from __future__ import annotations

import time
from datetime import date

import pytest

from finbuzz.data import periods, rule_topics, rule_words

from .fake_data import FakeData
from .test_everyday import DAY, _today, ask  # noqa: F401


def headline(ask, question: str, **more) -> str:
    found = ask(question, **({"question": question, **more} if more else {}))
    assert found["payload"], found["reason"]
    return found["payload"]["headline"]


def facts(ask, question: str, **more) -> dict:
    found = ask(question, **({"question": question, **more} if more else {}))
    assert found["payload"], found["reason"]
    return {f["label"]: f["value"] for f in found["payload"]["facts"]}


# A week, a month, a year


@pytest.mark.parametrize(
    ("question", "part"),
    [("is market open next week",
      "No weekday from 28 Dec 2026 to 03 Jan 2027 is a trading holiday in India."),
     ("kya market agle hafte khula hai", "from 28 Dec 2026 to 03 Jan 2027"),
     ("is market open this week",
      "in India from 21 Dec 2026 to 27 Dec 2026: Friday, 25 Dec 2026 (Christmas)."),
     ("is market open in january", "in India in January 2027: Tuesday, 26 Jan 2027 (Republic Day)"),
     ("any trading holiday next month", "in January 2027: Tuesday, 26 Jan 2027 (Republic Day)."),
     ("trading holidays in july 2027", "No weekday in July 2027 is a trading holiday in India."),
     ("trading holidays next year", "10 weekdays of 2027 are trading holidays in India."),
     ("stock market open this weekend", "Saturday, 26 Dec 2026: the exchange is closed"),
     ("is market open on monday next week", "Monday, 28 Dec 2026: the exchange is open."),
     ("is market open on new year", "Friday, 01 Jan 2027: the exchange is open."),
     ("is the market open on new year's eve", "Thursday, 31 Dec 2026: the exchange is open."),
     ("is market open on 29 february", "Tuesday, 29 Feb 2028"),
     ("is the market open on christmas", "Saturday, 25 Dec 2027 (Christmas)")],
)  # fmt: skip
def test_a_period_is_not_answered_with_today(ask, question, part) -> None:
    if "29 february" in question:  # Its list of holidays does not exist yet, and that is said.
        found = ask(question)
        assert found["payload"] is None and "2028" in found["reason"]
        return
    assert part in headline(ask, question)


@pytest.mark.parametrize(
    ("question", "part"),
    [("is us market open on thanksgiving", "November 2027: Thursday, 25 Nov 2027."),
     ("is us market open on christmas", "December 2026: Friday, 25 Dec 2026."),
     ("is nyse open on independence day", "July 2027: Monday, 05 Jul 2027."),
     ("is nasdaq open on labor day", "September 2027: Monday, 06 Sep 2027."),
     ("is nyse open on good friday", "weekdays of 2026 are trading holidays in the United States")],
)  # fmt: skip
def test_a_festival_abroad_is_not_the_one_at_home(ask, question, part) -> None:
    assert part in headline(ask, question)


@pytest.mark.parametrize(
    ("today", "question", "month", "first", "last"),
    [("2026-12-31", "next month", 0, "2027-01-01", "2027-01-31"),
     ("2026-12-28", "this week", 0, "2026-12-28", "2027-01-03"),
     ("2027-01-03", "next week", 0, "2027-01-04", "2027-01-10"),
     ("2027-01-03", "weekend", 0, "2027-01-02", "2027-01-03"),
     ("2028-01-31", "next month", 0, "2028-02-01", "2028-02-29"),
     ("2026-12-26", "in december", 12, "2026-12-01", "2026-12-31"),
     ("2026-12-26", "in march 2025", 3, "2025-03-01", "2025-03-31"),
     ("2026-12-26", "next year", 0, "2027-01-01", "2027-12-31")],
)  # fmt: skip
def test_the_days_of_a_period(today, question, month, first, last) -> None:
    found = periods.named(question, date.fromisoformat(today), month)
    assert found == (date.fromisoformat(first), date.fromisoformat(last))


# A day that a holiday moves


def test_money_of_a_sale_before_a_holiday_comes_a_day_later(ask) -> None:
    found = facts(ask, "when will i get money if i sell on 25 january 2027")
    assert found["Settled on"] == "Wednesday, 27 Jan 2027"


def test_no_money_comes_in_the_hour_of_diwali(ask) -> None:
    """28 October 2027 is the Thursday before; the Friday has only the special session."""
    data = FakeData(today=DAY)
    found = ask("", data=data, **{"question": "settlement", "on": "2027-10-28"})
    held = {f["label"]: f["value"] for f in found["payload"]["facts"]}
    assert held["Settled on"] == "Monday, 01 Nov 2027"


@pytest.mark.parametrize(
    ("on", "expires"),
    [("2027-01-21", "Monday, 25 Jan 2027"), ("2027-01-25", "Monday, 25 Jan 2027"),
     ("2027-01-26", "Monday, 25 Jan 2027"), ("2027-01-27", "Tuesday, 02 Feb 2027"),
     ("2027-02-02", "Tuesday, 02 Feb 2027")],
)  # fmt: skip
def test_an_expiry_on_a_holiday_is_the_trading_day_before(ask, on, expires) -> None:
    assert facts(ask, "weekly expiry nifty", on=on)["Weekly contracts, Nifty 50"] == expires


# Words that were not used


def test_words_that_were_not_used_stand_before_everything_else(ask) -> None:
    notes = ask("stcg tax rate for my brother suresh")["payload"]["notes"]
    assert notes[0].startswith("Not used of your question: “brother”, “suresh”.")


def test_no_word_for_early_is_a_festival() -> None:
    for word in ("premature", "early exit", "jaldi"):
        assert not rule_words.read(f"ppf {word}", DAY).festival


@pytest.mark.parametrize(
    "question",
    ["gst on restaurant", "stamp duty on flat", "bank holiday tomorrow", "is bank open tomorrow",
     "nps tier 2 tax", "making charges gold", "leverage limit", "penalty for late itr",
     "share transfer to wife", "loan against shares", "credit card charges", "interest rate"],
)  # fmt: skip
def test_what_only_sounds_like_a_rule_gets_none(ask, question) -> None:
    found = ask(question)
    assert found["payload"] is None and "not shown instead" in found["reason"]


def test_a_long_or_strange_question_is_read_quickly() -> None:
    for question in (
        "tax " * 50,
        "a" * 200,
        "((((" * 50,
        "bought in " * 20,
        "1,1," * 50,
        "है" * 100,
    ):
        begun = time.perf_counter()
        rule_topics.find(rule_words.read(question[:200], DAY))
        assert time.perf_counter() - begun < 1, question[:20]


# Words that turn a question around


@pytest.mark.parametrize(
    ("question", "part"),
    [("do i pay tax if i dont sell shares", "Without a sale there is no gain to be taxed"),
     ("tax on shares without selling", "Without a sale there is no gain to be taxed"),
     ("unrealised gains tax", "Without a sale there is no gain to be taxed"),
     ("is ltcg not taxed up to 1.25 lakh", "free of tax up to ₹1,25,000"),
     ("stcg rate for shares sold before 23 july 2024", "On 22 Jul 2024: "),
     ("stcg rate for shares sold before 23 july 2024", "months: 15%"),
     ("stcg rate after 22 july 2024", "months: 20%"),
     ("stt on options before 1 april 2026", "when you sell: 0.1% of"),
     ("stt on options last year", "On 26 Dec 2025: "),
     ("buyback tax before 1 april 2026", "is taxed like a dividend"),
     ("buyback tax last year", "is taxed like a dividend"),
     ("nifty lot size before 31 december 2025", "Lot size of Nifty 50: 75 shares"),
     ("what was the old rate of stcg", "months: 15%"),
     ("pehle stcg kitna tha", "months: 15%"),
     ("previous stt rate on futures", "On 31 Mar 2026: "),
     ("i bought shares last year, tax if i sell now", "On 26 Dec 2026: Shares and equity funds"),
     ("stcg lagta hai ya nahi", "months: 20%")],
)  # fmt: skip
def test_not_before_after_and_last_change_the_answer(ask, question, part) -> None:
    assert part in headline(ask, question)


@pytest.mark.parametrize(
    ("question", "part"),
    [("market open day after tomorrow", "Monday, 28 Dec 2026: the exchange is open"),
     ("was market open day before yesterday", "Thursday, 24 Dec 2026: the exchange is open"),
     ("is market open in 3 days", "Tuesday, 29 Dec 2026"),
     ("market 3 din baad khula hai", "Tuesday, 29 Dec 2026"),
     ("is market open the day after christmas", "Saturday, 26 Dec 2026"),
     ("is market open day before holi", "Sunday, 21 Mar 2027"),
     ("why market closed last monday", "Monday, 21 Dec 2026"),
     ("market closed last week", "from 14 Dec 2026 to 20 Dec 2026"),
     ("market holidays us 2027", "holidays in the United States"),
     ("tell us if market is open tomorrow", "Sunday, 27 Dec 2026"),
     ("is market open on 29 october 2027", "It is a special session")],
)  # fmt: skip
def test_a_day_beside_another_is_counted(ask, question, part) -> None:
    assert part in headline(ask, question)


@pytest.mark.parametrize(
    ("question", "part"),
    [("stt if i do not sell", "The rules here are for a sale"),
     ("tax on dividend i got in 2019", "not one clear day"),
     ("tax on buyback money i got in 2025", "not one clear day"),
     ("buyback tax before october 2024", "it starts on 01 Oct 2024"),
     ("was market open on diwali last year", "nothing for 26 Dec 2025"),
     ("commodity market open on 26 january", "holidays of the commodity exchanges are not"),
     ("is currency market open tomorrow", "holidays of currency trading are not"),
     ("stock market timing us", "hours of the American exchanges are not"),
     ("is market open from 24 to 27 december", "names two days"),
     ("is market open on 1 and 2 january", "names two days"),
     ("when will i get money after redeeming mutual fund", "A fund pays its units back itself"),
     ("tax on nasdaq etf", "depends on what it holds"),
     ("dp charges of nsdl", "nothing about nsdl"),
     ("tax on interest on nsc", "has nothing about")],
)  # fmt: skip
def test_what_cannot_be_known_is_not_answered_with_something_near(ask, question, part) -> None:
    found = ask(question)
    assert found["payload"] is None and part in found["reason"], found


@pytest.mark.parametrize(
    ("question", "part"),
    [("tax on gold fund", "units of gold funds held for more than 24 months"),
     ("stt on mutual funds", "0% when you buy and 0.001% when you sell"),
     ("stt on etf", "0% when you buy and 0.001% when you sell"),
     ("is ppf interest taxable", "PPF: the interest and what is paid out are free of tax"),
     ("tax on nps withdrawal", "60% is free of tax"),
     ("sgb early exit tax", "When the RBI pays a gold bond back"),
     ("gift from cousin tax", "Friends and cousins are no relatives here"),
     ("how long does trading stop if nifty falls 10%", "10% before 13:00: 45 minutes")],
)  # fmt: skip
def test_the_answer_is_about_the_thing_that_was_asked(ask, question, part) -> None:
    assert part in headline(ask, question)


@pytest.mark.parametrize(
    ("question", "words"),
    [("stcg tax old regime", "“old”, “regime”"), ("gift from employer tax", "“employer”"),
     ("stamp duty on shares transfer", "“transfer”"),
     ("ppf limit both husband and wife", "“husband”")],
)  # fmt: skip
def test_known_words_that_the_rule_leaves_out_are_named_too(ask, question, words) -> None:
    assert ask(question)["payload"]["notes"][0].startswith(f"Not used of your question: {words}.")
