"""The hundred questions of everyday.yaml, each asked as it is typed, on 26 December 2026.

A question for `data.rule` is typed into Market rule on a day; another one is worked out by its
service with the values of the list. Every text and figure that was worked out by hand before must
be in the answer. An honest no must be a no, and must say where to look.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path

import pytest
import yaml

from finbuzz.core.db import Database
from finbuzz.data import rule_topics, rule_words, rulebook
from finbuzz.services import saving
from finbuzz.services.rule_text import short

from . import portfolio_help
from .fake_data import FakeData
from .service_help import run_capability

DAY = date(2026, 12, 26)
NOW = datetime(2026, 12, 26, 12, 0, tzinfo=saving.ZONES["IN"])
ASKED = yaml.safe_load(Path(__file__).with_name("everyday.yaml").read_text(encoding="utf-8"))
MORE = yaml.safe_load(Path(__file__).with_name("everyday_more.yaml").read_text(encoding="utf-8"))
MOST = 1_000
NOT_YET = {"epf.interest"}
"""The rate of a year is named near its end, so on this day the rule has none, and says so."""


@pytest.fixture(autouse=True)
def _today(monkeypatch) -> None:
    monkeypatch.setattr(saving, "now", lambda market: NOW.astimezone(saving.ZONES[market]))


@pytest.fixture
def web(settings):
    held = Database(settings.app_url)
    held.open()
    yield held
    held.close()


def _market() -> FakeData:
    data = FakeData(today=DAY)
    data.holiday(date(2026, 12, 25), date(2027, 1, 26))
    return data


@pytest.fixture
def ask(db, founder):
    def run(question: str, /, *, data=None, service: str = "data.rule", **given) -> dict:
        given = given or {"question": question}
        held = run_capability(db, founder, service, given, data=data or _market())
        assert held["status"] == "done", held
        return {**held["result"], "reason": held.get("reason") or ""}

    return run


def figures(found: dict) -> list[float]:
    """Every number of the first lines, the facts and the tables."""
    said = found["payload"]
    held = [f["value"] for f in said["facts"]]
    held += [cell for t in said["tables"] for row in t["rows"] for cell in row]
    held += [float(n) for n in re.findall(r"\d+(?:\.\d+)?", _plain(said["headline"]))]
    return [float(v) for v in held if isinstance(v, int | float) and not isinstance(v, bool)]


def shown(found: dict) -> str:
    said = found["payload"]
    return " ".join([said["headline"], *said["notes"], json.dumps(
        [said["facts"], [t["rows"] for t in said["tables"]]], ensure_ascii=False)])  # fmt: skip


def faults(one: dict, found: dict) -> list[str]:
    """What the answer lacks. Nothing: it is right."""
    if one["by"] == "none":
        if found["payload"]:
            return [f"an answer where none is: {found['payload']['headline']}"]
        text = found["reason"].split("not shown instead")
        return [] if len(text) == 2 and len(text[1]) > MOST // 50 else ["no place to look"]
    if not found["payload"]:
        return [f"no answer: {found['reason']}"]
    text, held = shown(found), figures(found)
    lacks = [f"“{t}” is missing" for t in one.get("want") or [] if t.lower() not in text.lower()]
    for about in one.get("want_about") or []:
        if not any(abs(v - about["value"]) <= about["within"] + 1e-9 for v in held):
            lacks.append(f"{about['value']} is missing")
    return [f"{lack} in: {found['payload']['headline']}" for lack in lacks]


@pytest.mark.parametrize("one", ASKED + MORE, ids=[a["id"] for a in ASKED + MORE])
def test_the_question_gets_the_answer_that_was_worked_out_by_hand(
    ask, db, web, founder, one
) -> None:
    data = None
    if one["by"] == "portfolio.show":
        data = portfolio_help.market()
        portfolio_help.saved(db, web, founder, data=data, holdings=portfolio_help.TYPED)
    typed = one["by"] in ("data.rule", "none")
    given = {} if typed else one["given"]
    found = ask(one["ask"], data=data, service="data.rule" if typed else one["by"], **given)
    assert not faults(one, found), faults(one, found)


def test_the_list_is_whole() -> None:
    assert len({a["id"] for a in ASKED}) == len(ASKED)
    assert sum(a["lang"] == "hi" for a in ASKED) >= len(ASKED) // 5
    assert all(a.get("page") for a in ASKED)


# How a question is read


def read(question: str) -> rule_words.Read:
    return rule_words.read(question, DAY)


def test_a_word_nobody_knows_silences_a_topic() -> None:
    """The unknown word may be what the question is about."""
    for question in (
        "capital gains tax in Japan", "tax on shares of a private trust", "lottery tax",
        "tax on house sale", "section 54 gain exemption", "stop loss limit", "gold price",
        "tax on salary", "how to make profit in share market", "is reliance a good buy",
        "return on shares", "nifty target tomorrow", "option chain", "ipo gmp",
    ):  # fmt: skip
        assert rule_topics.find(read(question)) is None, question


@pytest.mark.parametrize(
    ("question", "topic"),
    [("stcg vs ltcg", "gains_short_long"), ("12 lakh tax free shares profit", "lakh_free"),
     ("tax on 5 lakh profit in shares", "gains"), ("ltcg tax fy 2026-27", "long_gain"),
     ("us stocks tax", "foreign_tax"), ("sovereign gold bond tax", "sgb_tax"),
     ("gold etf tax", "gold"), ("new vs old regime", "regimes"), ("which itr for fno", "form"),
     ("intraday charges", "intraday_charges"), ("option selling charges", "fo_charges"),
     ("closing auction time", "auction"), ("mcx timing", "hours_commodity"),
     ("fno market timing", "hours_fo"), ("t+1 settlement", "settlement")],
)  # fmt: skip
def test_a_broad_question_finds_its_topic(question, topic) -> None:
    found = rule_topics.find(read(question))
    assert found and found.id == topic


def test_a_slip_is_put_right_and_named_and_a_strange_word_is_not() -> None:
    assert read("dividned tax").fixed == {"dividned": "dividend"}
    assert read("captial gians tax").words == ["capital_gain"]
    for strange in ("tractor", "lottery", "pension", "japan", "inflation", "tiger", "loan"):
        assert strange not in read(f"{strange} tax").fixed, strange


@pytest.mark.parametrize(
    ("question", "day"),
    [("is the market open tomorrow", "2026-12-27"), ("kal market khula hai", "2026-12-27"),
     ("kal market khula tha kya", "2026-12-25"), ("market open on monday", "2026-12-28"),
     ("aaj market band hai", "2026-12-26"), ("market open on 1 january", "2027-01-01"),
     ("is market open 25 december", "2027-12-25")],
)  # fmt: skip
def test_the_day_of_a_question_is_understood(question, day) -> None:
    assert read(question).day == date.fromisoformat(day)


@pytest.mark.parametrize(
    ("question", "begin"),
    [("is the market open on holi", "Monday, 22 Mar 2027 (Holi): the exchange is closed"),
     ("republic day ko market khula hai kya", "Tuesday, 26 Jan 2027 (Republic Day): the exchange"),
     ("was the market closed on good friday 2026", "Friday, 03 Apr 2026 (Good Friday): the exch"),
     ("eid pe share market band hai", "Wednesday, 10 Mar 2027 (Id-Ul-Fitr (Ramadan Eid)): the"),
     ("bakrid market holiday", "Monday, 17 May 2027 (Bakri Id): the exchange is closed"),
     ("is market open on christmas", "Saturday, 25 Dec 2027 (Christmas): the exchange is closed")],
)  # fmt: skip
def test_a_festival_is_the_day_the_exchange_names(ask, question, begin) -> None:
    data = FakeData(today=DAY)
    data.holiday(date(2026, 4, 3), date(2027, 1, 26), date(2027, 3, 10), date(2027, 3, 22),
                 date(2027, 5, 17))  # fmt: skip
    assert ask(question, data=data)["payload"]["headline"].startswith(begin)


@pytest.mark.parametrize(
    "question",
    ["gold rate today", "share price", "when to sell", "how to make profit in share market",
     "return on shares", "how much loss is too much", "how to open account", "tax limit",
     "loan against ppf", "epf withdrawal tax", "gst on restaurant",
     "is bank open tomorrow", "nifty prediction", "market fall today why", "sip limit"],
)  # fmt: skip
def test_what_only_sounds_like_a_rule_gets_none(ask, question) -> None:
    found = ask(question)
    assert found["payload"] is None and "not shown instead" in found["reason"]


def test_whether_the_market_is_open(ask, monkeypatch) -> None:
    shut = ask("is the market open tomorrow")["payload"]["headline"]
    assert shut == ("Sunday, 27 Dec 2026: the exchange is closed, it is a weekend. It opens again "
                    "on Monday, 28 Dec 2026.")  # fmt: skip
    monday = ask("market open time on monday")["payload"]["headline"]
    assert "the exchange is open. Shares trade from 09:15 to 15:30" in monday
    for hour, part in ((8, "not begun yet"), (11, "open now"), (16, "it is over")):
        at = datetime(2026, 12, 28, hour, 0, tzinfo=saving.ZONES["IN"])
        monkeypatch.setattr(saving, "now", lambda market, at=at: at)
        assert part in ask("is the market open now")["payload"]["headline"], hour


def test_the_hour_of_diwali_is_not_a_whole_day(ask) -> None:
    data = FakeData(today=DAY)
    data.trading_days = lambda start, end, market="IN": _Days([start])  # type: ignore
    said = ask("is the market open on 8 November 2026", data=data)["payload"]["headline"]
    assert "14:20 to 15:30 Indian time only" in said


class _Days(list):
    notes = ()


def test_a_question_about_the_past_gets_the_rule_of_the_past(ask) -> None:
    said = ask("tax on short term gains on 1 June 2024")["payload"]["headline"]
    assert said.startswith("On 01 Jun 2024") and "15%" in said and "20%" not in said
    assert ask("ltcg tax in 2019")["reason_code"] == "which_day"


def test_an_unchecked_rule_in_a_sentence_is_named(ask) -> None:
    found = ask("fno tax")["payload"]
    assert "Not all of it is checked on the official page yet" in found["headline"]
    assert "Nobody has yet compared these with the official page" in str(found["notes"])
    assert "Not all of it" not in ask("market timing")["payload"]["headline"]


# The topics themselves


@pytest.mark.parametrize("topic", rule_topics.topics(), ids=lambda t: t.id)
def test_every_figure_of_a_sentence_is_in_its_rules(topic) -> None:
    rules = {name: rulebook.value(name, DAY) for name in topic.rules if name not in NOT_YET}
    held = " ".join(f"{r.value} {r.unit} {r.note} {r.start} {short(r)}" for r in rules.values())
    said = topic.sentence(rules, short)
    assert "{" not in said and bool(said) == bool(topic.says)
    own = re.sub(r"\{[^}]+\}|\b(?:87A|80C|80D)\b|(?:Nifty|Next) 50", "", topic.says)
    for number in re.findall(r"\d+(?:[.:]\d+)?", _plain(own)):
        assert re.search(rf"(?<!\d){re.escape(number)}(?!\d)", _plain(held)), number


def _plain(text: str) -> str:
    return re.sub(r"(\d),(?=\d)", r"\1", text)


def test_no_topic_hides_behind_another() -> None:
    """Each is found by at least one of its own ways to ask."""
    for topic in rule_topics.topics():
        found = set()
        for ask in topic.asks:
            hit = rule_topics.find(rule_words.Read(ask.split(), []))
            found.add(hit.id if hit else "")
        assert topic.id in found, topic.id
