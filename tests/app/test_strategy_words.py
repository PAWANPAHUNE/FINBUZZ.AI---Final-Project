"""From words to exact rules. The models here are scripted: no real one is asked."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from finbuzz.models import prompts
from finbuzz.models.contracts import ProviderError, Reply
from finbuzz.models.groq import _strict
from finbuzz.quant import formula, say, spec
from finbuzz.services.registry import get
from finbuzz.services.strategy import choose, evidence, shown, words, write
from finbuzz.services.strategy.said import figures, impossible, plain

from .conftest import HOME, member
from .fakes import Fake
from .service_help import run_capability

CASES = {c["id"]: c for c in yaml.safe_load(
    Path(__file__).with_name("strategy_words.yaml").read_text(encoding="utf-8"))}  # fmt: skip
FIRST = CASES["average-and-rsi"]
GOOD = [c for c in CASES.values() if "reply" in c]
REFUSED = [c for c in CASES.values() if "refused" in c]


def reply(case: dict = FIRST, **changed: object) -> Reply:
    held = words.Draft.model_validate(copy.deepcopy(case["reply"]) | changed)
    data = held.model_dump(mode="json")
    return Reply(text=json.dumps(data), data=data)


def asked(db, user, *script, said: str = FIRST["words"], market: str = "IN") -> tuple[dict, Fake]:
    groq = Fake(*script)
    given = {"words": said, "market": market}
    return run_capability(db, user, "strategy.from_words", given, groq=groq), groq


def told(run: dict) -> dict:
    assert run["result"]["payload"], run["reason"]
    return run["result"]["payload"]


def rule(text: str, *quotes: str) -> dict:
    return {"rule": text, "words": list(quotes)}


def figure(value: float, quote: str) -> dict:
    return {"value": value, "words": quote}


# The ten descriptions


@pytest.mark.parametrize("case", GOOD, ids=[c["id"] for c in GOOD])
def test_a_description_becomes_exactly_these_rules(db, founder, case) -> None:
    run, groq = asked(db, founder, reply(case), said=case["words"], market=case["market"])
    data = told(run)["data"]
    made = spec.read(data["strategy"])
    wanted = spec.build({**case["strategy"], "id": made.id, "title": made.title})
    assert shown.changes(spec.plain(wanted), spec.plain(made)) == []
    assert data["says"] == say.plainly(wanted) and data["digest"] == spec.digest(made)
    assumed = " ".join([*data["assumed"], *data["read"]]).replace("-week", " weeks")
    assert not [w for w in case["assumed"] if w not in assumed], assumed
    assert data["unused"] == data["doubts"] == [] and run["result"]["status"] == "ok"
    assert len(groq.seen) == 1


@pytest.mark.parametrize("case", REFUSED, ids=[c["id"] for c in REFUSED])
def test_what_daily_prices_cannot_say_is_refused_before_a_model_is_asked(
    db, founder, case
) -> None:  # fmt: skip
    run, groq = asked(db, founder, reply(), said=case["words"])
    assert run["result"]["payload"] is None and groq.seen == []
    assert run["reason"].startswith("could not make exact rules, unclear: ")
    assert not [w for w in case["refused"] if w not in run["reason"]], run["reason"]


def test_there_are_ten_and_two_cannot_be_done() -> None:
    assert len(CASES) == 10 and len(REFUSED) == 2


# What the person sees


def test_the_page_shows_sentences_of_code_and_no_word_of_the_model(db, founder) -> None:
    run, _ = asked(db, founder, reply())
    seen = told(run)
    tables = {t["title"]: [r[0] for r in t["rows"]] for t in seen["tables"]}
    says = tables["The rules in words"]
    assert says == say.plainly(spec.read(seen["data"]["strategy"]))
    assert "Sells 20 days after the purchase." in says
    assumed = tables["Assumed, because your words do not say it"]
    assert any("5 basis points" in a for a in assumed)
    assert any("At most 5% of a day's volume" in a for a in assumed)
    # What the person did say is not in the list of what they did not.
    assert not [a for a in assumed if "10 shares" in a or "8%" in a or "20 days" in a]
    assert not get("strategy.from_words").explains
    # Each piece of the words stands beside what it became.
    [beside] = [t for t in seen["tables"] if t["title"] == "Your words and what was made of them"]
    assert ["The stop", "8% down", "8%"] in beside["rows"]
    [buys] = [r for r in beside["rows"] if r[0] == "The rule to buy"]
    assert "the RSI of the close over 14 days is below 30" in buys[2] and "RSI under 30" in buys[1]


def test_the_shown_lines_can_be_copied_and_give_the_same_rules(db, founder) -> None:
    for case in GOOD:
        run, _ = asked(db, founder, reply(case), said=case["words"], market=case["market"])
        [lines] = [t for t in told(run)["tables"] if t["title"].startswith("The rules as a file")]
        # A page takes the spaces at the beginning of each line away.
        copied = "\n".join(" ".join(row[0].split()) for row in lines["rows"])
        data = told(run)["data"]
        assert spec.digest(spec.read(copied)) == data["digest"]
        assert "\n" in data["strategy"]  # The backtest knows a file by its lines.


def test_the_same_words_have_one_id_and_other_words_another(db, founder) -> None:
    said = (FIRST["words"], f"  {FIRST['words']} ", f"{FIRST['words']} please")
    made = [told(asked(db, founder, reply(), said=s)[0])["data"]["strategy"] for s in said]
    ids = [spec.read(text).id for text in made]
    assert ids[0] == ids[1] != ids[2]


# A model that does not do what it should


def test_a_forbidden_formula_goes_back_once_with_the_fault(db, founder) -> None:
    quote = FIRST["reply"]["buy"]["words"]
    bad = reply(buy=rule("__import__('os') and close > sma(close, 200)", *quote))
    run, groq = asked(db, founder, bad, reply())
    assert told(run)["data"]["assumed"] and len(groq.seen) == 2
    again = groq.seen[1][1].messages[0]["content"]
    assert "there is no function called __import__" in again and "Your last form" in again
    assert "nothing in the form stands on" not in again

    run, groq = asked(db, founder, bad)
    assert run["result"]["payload"] is None and len(groq.seen) == 2
    assert "could not make exact rules, unclear: the rule to buy" in run["reason"]


def test_eight_percent_never_becomes_eight_hundredths(db, founder) -> None:
    run, groq = asked(db, founder, reply(stop_percent=figure(0.08, "8% down")))
    assert run["result"]["payload"] is None and len(groq.seen) == 2
    assert "the stop: 8% is typed as 8, not as 0.08" in run["reason"]
    run, _ = asked(db, founder, reply(buy=rule("change(close, 200) < -0.08", "200-day average")))
    assert "the number 0.08 is not in the words" in run["reason"]


ADDED = {
    "a number nobody named": {"buy": rule(
        "close > sma(close, 200) and rsi(close, 14) < 30 and volume_ratio(20) > 1.5",
        "close above their 200-day average with RSI under 30")},
    "another level": {"buy": rule("close > sma(close, 200) and rsi(close, 14) < 35",
                                  "close above their 200-day average with RSI under 30")},
    "another period": {"buy": rule("close > sma(close, 100) and rsi(close, 14) < 30",
                                   "close above their 200-day average with RSI under 30")},
    "a target": {"target_percent": figure(25, "sell after 20 days")},
    "a target with an invented quote": {"target_percent": figure(25, "take profit at 25%")},
    "the days as a percentage": {"target_percent": figure(20, "sell after 20 days")},
    "the stop as a target": {"target_percent": figure(8, "8% down")},
    "the stop as days": {"after_days": figure(8, "8% down")},
    "a week": {"choose": {"every": "week", "words": "sell after 20 days"}},
    "futures": {"futures": {"name": "futures", "words": "Nifty 50 shares"}},
    "another index": {"index": {"name": "NIFTY500", "words": "Nifty 50"}},
    "a slippage": {"slippage_percent": figure(1, "1% risk each")},
}  # fmt: skip


@pytest.mark.parametrize("name", ADDED)
def test_what_nobody_asked_for_is_refused(db, founder, name) -> None:
    run, groq = asked(db, founder, reply(**ADDED[name]))
    assert run["result"]["payload"] is None, told(run)["data"]
    assert run["reason"].startswith("could not make exact rules, unclear: ")
    assert len(groq.seen) == 2


def test_an_added_rule_without_a_number_is_told_as_such(db, founder) -> None:
    quote = FIRST["reply"]["buy"]["words"]
    more = "close > sma(close, 200) and rsi(close, 14) < 30 and close > open"
    run, groq = asked(db, founder, reply(buy=rule(more, *quote)))
    [first, *_] = told(run)["data"]["doubts"]
    assert first.startswith("the rule to buy: no word in") and "opening price" in first
    assert run["result"]["status"] == "partial" and "see below" in told(run)["headline"]
    assert len(groq.seen) == 2
    # The model gets the chance to take it out, and then nothing is left of it.
    run, _ = asked(db, founder, reply(buy=rule(more, *quote)), reply())
    assert told(run)["data"]["doubts"] == []
    assert "open" not in spec.read(told(run)["data"]["strategy"]).enter


def test_a_rule_that_points_the_other_way_is_told(db, founder) -> None:
    quote = FIRST["reply"]["buy"]["words"]
    turned = reply(buy=rule("close > sma(close, 200) and rsi(close, 14) > 30", *quote))
    run, _ = asked(db, founder, turned)
    assert "point in different directions" in told(run)["data"]["doubts"][0]


def test_a_number_that_is_left_out_is_asked_about_and_then_told(db, founder) -> None:
    lost = reply(risk_percent=None)
    run, groq = asked(db, founder, lost)
    again = groq.seen[1][1].messages[0]["content"]
    assert "nothing in the form stands on the number in “1% risk each”" in again
    assert told(run)["data"]["unused"] == ["1% risk each"]
    assert run["result"]["status"] == "partial"
    assert "became no rule" in told(run)["headline"]


def test_a_wish_that_became_no_rule_is_shown(db, founder) -> None:
    said = f"{FIRST['words']}. Skip shares my brother dislikes strongly"
    run, _ = asked(db, founder, reply(), said=said)
    assert told(run)["data"]["unused"] == ["skip shares my brother dislikes strongly"]
    run, _ = asked(db, founder, reply(left_over=["Skip shares my brother dislikes"]), said=said)
    assert told(run)["data"]["unused"] == ["skip shares my brother dislikes"]


def test_a_question_for_advice_gets_no_rule(db, founder) -> None:
    said = "What would you suggest for Nifty 50? I have no idea what to buy or when to sell"
    index = {"name": "NIFTY50", "words": "Nifty 50"}
    ideas = [
        words.Draft(index=index).model_dump(),
        words.Draft(
            index=index, buy=rule("close > sma(close, 200)", "What would you suggest"),
            stop_percent=figure(8, "when to sell"),
        ).model_dump(),
        words.Draft(
            index=index, buy=rule("close > open", "What would you suggest"),
            sell_when=rule("close < open", "when to sell"),
        ).model_dump(),
    ]  # fmt: skip
    for data in ideas:
        run, _ = asked(db, founder, Reply(text="", data=data), said=said)
        assert run["result"]["payload"] is None, told(run)["data"]
        assert "unclear" in run["reason"]


def test_what_the_model_cannot_say_exactly_is_refused(db, founder) -> None:
    said = "Buy Nifty 50 shares when they look weak, sell after 20 days"
    cannot = [{"words": "when they look weak", "why": "not_exact"}]
    data = words.Draft(index={"name": "NIFTY50", "words": "Nifty 50"}, cannot=cannot).model_dump()
    run, groq = asked(db, founder, Reply(text="", data=data), said=said)
    assert "“when they look weak”: no exact rule can be made of this" in run["reason"]
    # The model may have thrown too much away, so it looks once more. Then it is a no.
    assert len(groq.seen) == 2


def test_what_only_the_person_can_say_is_never_filled_in(db, founder) -> None:
    run, _ = asked(db, founder, reply(buy=None))
    assert run["result"]["payload"] is None and "when to buy" in run["reason"], run["reason"]
    for gone, point in (
        ({"index": None}, "shares"), ({"stop_percent": None, "after_days": None}, "sell"),
    ):  # fmt: skip
        run, groq = asked(db, founder, reply(**gone))
        data = told(run)["data"]
        assert data["status"] == "choose" and data["strategy"] is None
        assert [p["id"] for p in data["points"]] == [point]
        # The words name both, so the model is asked to look again before the person is.
        assert len(groq.seen) == 2


def test_an_answer_that_is_no_form_is_a_plain_reason(db, founder) -> None:
    odd = Reply(text="{}", data={"buy": "close > open", "advice": "buy INFY"})
    run, groq = asked(db, founder, odd, reply())
    assert told(run)["data"]["strategy"] and "advice" in groq.seen[1][1].messages[0]["content"]
    broken = ProviderError("bad_output", "the answer did not fit the form")
    groq, claude = Fake(broken), Fake(broken)
    given = {"words": FIRST["words"]}
    run = run_capability(db, founder, "strategy.from_words", given, groq=groq, claude=claude)
    assert run["status"] == "done" and "no model gave an answer" in run["reason"]


def test_the_model_gets_the_words_the_formulas_and_nothing_else(db, founder) -> None:
    _, groq = asked(db, founder, reply())
    [(_, request)] = groq.seen
    assert request.task_class == "structured" and request.tools == ()
    assert request.messages[0]["content"].endswith(FIRST["words"])
    assert not [n for n in formula.FUNCTIONS if f"- {n}(" not in request.system]
    assert "INDIAVIX" not in request.messages[0]["content"]


def test_the_form_fits_the_strict_mode_of_the_provider() -> None:
    """Every record needs named fields: a record with free names would be refused there."""

    def check(part: object) -> None:
        if isinstance(part, list):
            for inside in part:
                check(inside)
        elif isinstance(part, dict):
            if part.get("type") == "object":
                assert part["additionalProperties"] is False and part["properties"]
                assert part["required"] == list(part["properties"])
            for inside in part.values():
                check(inside)

    check(_strict(words.Draft.model_json_schema()))


def test_another_user_reads_the_reason_in_full(db, settings, owner) -> None:
    ravi = member(settings, owner, "ravi@example.com")
    for case in REFUSED:
        run, _ = asked(db, ravi, reply(), said=case["words"])
        assert "daily prices only" in run["reason"], run["reason"]


# Reading the words


def test_every_function_and_price_has_the_words_that_ask_for_it() -> None:
    assert set(evidence.ASKS) == {*formula.FUNCTIONS, *formula.SCALES}
    assert set(prompts.SEEDS) >= {words.PROMPT} and set(words.WHY) == set(words.Why.__args__)


@pytest.mark.parametrize(
    ("text", "value", "kind"),
    [("8% down", 8, "percent"), ("0.5 per cent", 0.5, "percent"),
     ("half a percent", 0.5, "percent"),
     ("after 20 days", 20, "days"), ("the 200dma", 200, "days"), ("52-week high", 252, "days"),
     ("six months", 126, "days"), ("a 1 year low", 252, "days"), ("20 din baad", 20, "days"),
     ("10 basis points", 10, "bps"), ("₹5,00,000", 500_000, "plain"), ("5 lakh", 500_000, "plain"),
     ("twenty-five shares", 25, "plain"), ("double its average", 2, "plain"),
     ("RSI14", 14, "plain"), ("below Rs.500", 500, "plain"), ("1½ times", 1.5, "plain"),
     ("one and a half percent", 1.5, "percent"), ("two hundred day average", 200, "days"),
     ("one hundred and fifty day average", 150, "days"), ("a quarter in each", 25, "percent"),
     ("at a yearly high", 252, "days"), ("20 calendar days", 20, "days")],
)  # fmt: skip
def test_a_figure_is_read_with_what_it_is_a_figure_of(text, value, kind) -> None:
    assert (value, kind) in [(float(s.value), s.kind) for s in figures(plain(text))]


@pytest.mark.parametrize(
    "text",
    ["buy at 9:20", "buy on a 5-minute chart", "sell at 3 pm", "exit before earnings",
     "sell short the weak ones", "buy call options",
     "do not buy when the news is bad", "intraday breakout"],
)  # fmt: skip
def test_impossible_words_are_seen(text) -> None:
    assert impossible(text)


@pytest.mark.parametrize(
    "text",
    ["put 20% in each", "never sell short", "ignore the news", "a risk of 1:2", "hold 20 days",
     "short-term dips", "a good result for me is 10%", "no options please",
     "a trailing 12 month return above 10%", "I have two options: buy or wait",
     "I look 10 minutes each evening", "use a trailing stop of 5%", "trail the stop"],
)  # fmt: skip
def test_ordinary_words_are_not(text) -> None:
    assert impossible(text) == []


# Checking


def checked(db, user, text: str) -> dict:
    return told(run_capability(db, user, "strategy.check", {"strategy": text}))


def test_a_changed_line_changes_its_sentence(db, founder) -> None:
    text = told(asked(db, founder, reply())[0])["data"]["strategy"]
    seen = checked(db, founder, text.replace("after_days: 20", "after_days: 30"))
    assert "Sells 30 days after the purchase." in seen["data"]["says"]
    assert seen["data"]["look_back"] == spec.look_back(spec.read(text)) == 199
    assert seen["data"]["faults"] == []


def test_every_fault_is_named_with_its_place(db, founder) -> None:
    text = shown.EXAMPLE.replace("enter: rising and rsi", "enter: rising and rsj").replace(
        "stop_percent: 8", "stop_percent: 800").replace("title:", "titel:")  # fmt: skip
    seen = checked(db, founder, text)
    places = [place for place, _ in seen["data"]["faults"]]
    assert {"enter", "exit.stop_percent", "titel", "title"} <= set(places)
    assert seen["data"]["strategy"] is None and "cannot be used yet" in seen["headline"]
    assert checked(db, founder, "Average and RSI")["data"]["faults"]
    assert checked(db, founder, "id: [a\n  b: c")["data"]["faults"][0][0].startswith("line")


def test_the_forms_open_and_show_their_example(asha) -> None:
    for name in ("from_words", "check", "save", "list", "show", "drop", "export", "import"):
        page = asha.get(f"/capabilities/strategy.{name}?example=1")
        assert page.status_code == 200, name
    sent = asha.post("/capabilities/strategy.save", headers={"Origin": HOME},
                     data={"name": "Mine", "strategy": "id: x"})  # fmt: skip
    assert sent.status_code == 422 and "this is missing" in sent.text


def test_words_that_an_agent_wrote_are_not_called_yours() -> None:
    def whose(kind: str, title: str, *chosen: str) -> list[str]:
        ctx = SimpleNamespace(run=SimpleNamespace(row={"kind": kind, "title": title}))
        given = write.WordsInput(words=FIRST["words"], chosen=list(chosen))
        return write._whose(ctx, given)

    assert whose("service", "Strategy from words") == []
    assert whose("gym", f"Make rules of this: {FIRST['words'].upper()}") == []
    [line] = whose("gym", "Find me a good strategy")
    assert "an agent wrote this description and not you" in line
    # The same for a choice: "you chose" would be a lie.
    asked_for = f"Make rules of this: {FIRST['words']}, with sell: stop 8"
    assert whose("gym", asked_for, "sell: stop 8") == whose("service", "", "sell: stop 8") == []
    [line] = whose("gym", asked_for, "sell: stop 8", "golden-cross: 20-over-50")
    assert line == "An agent chose these readings and not you: golden-cross: 20-over-50"
    rows = [["Golden cross", "golden cross", f"{choose.YOU}: 20 days over 50 days"]]
    assert write._by_whom(rows, [line])[0][2] == "an agent chose: 20 days over 50 days"
    assert write._by_whom(rows, []) == rows


PHRASES = [
    ("After the close of every Monday buy the three weakest Nifty 50 shares of the past week",
     rule("weekday() == 1 and rank(-change(close, 5)) <= 3", "After the close of every Monday",
          "three weakest Nifty 50 shares of the past week")),
    ("Buy Nifty 50 shares that rose 3 days in a row",
     rule("close > lag(close, 1) and lag(close, 1) > lag(close, 2) and "
          "lag(close, 2) > lag(close, 3)", "rose 3 days in a row")),
    ("Buy Nifty 50 shares within 5% of the 52 week high which beat the index over 3 months",
     rule("close >= highest(high, 252) * 0.95 and above_index(63) > 0",
          "within 5% of the 52 week high", "beat the index over 3 months")),
    ("Buy Nifty 50 shares not more than 10% below their 52-week high",
     rule("close >= highest(high, 252) * 0.9", "not more than 10% below their 52-week high")),
    ("Buy Nifty 50 shares that gap up more than 2% at the open",
     rule("open > lag(close, 1) * 1.02", "gap up more than 2% at the open")),
    ("Buy Nifty 50 shares on a golden cross of the 50 and 200 day averages",
     rule("sma(close, 50) > sma(close, 200) and lag(sma(close, 50), 1) <= "
          "lag(sma(close, 200), 1)", "golden cross of the 50 and 200 day averages")),
    ("Buy Nifty 50 shares priced below ₹500 with volume above average",
     rule("price < 500 and volume_ratio(20) > 1", "priced below ₹500", "volume above average")),
]  # fmt: skip


@pytest.mark.parametrize(("said", "buy"), PHRASES, ids=[p[0][8:40] for p in PHRASES])
def test_ordinary_ways_to_say_a_rule_are_understood_the_first_time(said, buy) -> None:
    said = f"{said}, sell after 4 days"
    draft = words.Draft(index={"name": "NIFTY50", "words": "Nifty 50"}, buy=buy,
                        after_days=figure(4, "after 4 days"))  # fmt: skip
    made, faults = write._made(draft, write.WordsInput(words=said), last=False)
    assert faults == [] and made.unused == []
    assert made.strategy.enter == formula.tidy(buy["rule"])


# A form that turns the words around. Found by a reviewer who tried to get wrong rules through.

RSI = rule("rsi(close, 14) < 30", "RSI is under 30")
IN_ALL = {"stop_percent": figure(8, "8% down"), "weight_percent": figure(10, "10% in each")}
STOP = IN_ALL["stop_percent"]
WHEN = "Buy Nifty 50 shares when "


def looked_at(said: str, *, last: bool = False, land: str = "IN", **form):
    held = {"index": {"name": "NIFTY50", "words": "Nifty 50"}, **form}
    return write._made(words.Draft.model_validate(held),
                       write.WordsInput(words=said, market=land), last=last)  # fmt: skip


TURNED = {
    "a fall as a rise": ("Buy Nifty 50 shares that fell more than 5% today",
                         "change(close, 1) > 5", "fell more than 5% today"),
    "a smaller fall": ("Buy Nifty 50 shares that fell more than 5% today",
                       "change(close, 1) > -5", "fell more than 5% today"),
    "above for below": (f"{WHEN}RSI(14) is below 30", "rsi(close, 14) > 30",
                        "RSI(14) is below 30"),
    "in Hinglish": ("Nifty 50 ke share kharido jab RSI 30 se kam ho", "rsi(close, 14) > 30",
                    "RSI 30 se kam ho"),
    "two averages": (f"{WHEN}the 50-day average is above the 200-day average",
                     "sma(close, 200) > sma(close, 50)",
                     "50-day average is above the 200-day average"),
    "quotes without the direction": (
        f"{WHEN}the close is above the 200-day average and RSI is under 30",
        "close < sma(close, 200) and rsi(close, 14) < 30", "200-day average", "RSI", "30"),
    "or for and": (f"{WHEN}close is above the 200-day average and RSI is under 30",
                   "close > sma(close, 200) or rsi(close, 14) < 30",
                   "close is above the 200-day average and RSI is under 30"),
    "and for or": (f"{WHEN}close is above the 200-day average or RSI is under 30",
                   "close > sma(close, 200) and rsi(close, 14) < 30",
                   "close is above the 200-day average or RSI is under 30"),
    "a not of its own": (f"{WHEN}RSI is under 30", "not rsi(close, 14) < 30", "RSI is under 30"),
    "do not buy": ("Do not buy Nifty 50 shares when RSI is under 30; buy them when it is above 50",
                   "rsi(close, 14) < 30 or rsi(close, 14) > 50", "RSI is under 30",
                   "it is above 50"),
    "a crossing": (f"{WHEN}the close crosses above the 50-day average", "close > sma(close, 50)",
                   "close crosses above the 50-day average"),
    "a crossing the other way": (
        f"{WHEN}the close crosses above the 50-day average",
        "close < sma(close, 50) and lag(close, 1) >= lag(sma(close, 50), 1)",
        "close crosses above the 50-day average"),
    "away from the high": ("Buy Nifty 50 shares within 5% of the 52-week high",
                           "close <= highest(high, 252) * 0.95",
                           "within 5% of the 52-week high"),
    "the strongest": ("Buy the 5 weakest Nifty 50 shares of the past week",
                      "rank(change(close, 5)) <= 5",
                      "5 weakest Nifty 50 shares of the past week"),
    "one day for a week": ("Buy Nifty 50 shares that fell more than 5% in a week",
                           "change(close, 1) < -5", "fell more than 5% in a week"),
    "one day for three": ("Buy Nifty 50 shares that fell 3 days in a row", "close < lag(close, 1)",
                          "fell 3 days in a row"),
    "Monday for January": ("Buy Nifty 50 shares in January", "weekday() == 1", "in January"),
    "Monday for Friday": ("Buy Nifty 50 shares on Fridays", "weekday() == 1", "on Fridays"),
    "the level as the days": (f"{WHEN}RSI(14) is below 30", "rsi(close, 30) < 14",
                              "RSI(14) is below 30"),
}  # fmt: skip


@pytest.mark.parametrize("name", TURNED)
def test_a_rule_that_turns_the_words_around_never_passes_in_silence(name) -> None:
    said, buy, *quotes = TURNED[name]
    said += ", sell 8% down. 10% in each."
    made, faults = looked_at(said, buy=rule(buy, *quotes), **IN_ALL)
    assert made is None and faults, "it goes back to the model once"
    made, faults = looked_at(said, last=True, buy=rule(buy, *quotes), **IN_ALL)
    assert faults if made is None else made.doubts or made.unused


PLACED = {
    "buy and sell": (f"{WHEN}RSI is under 30, sell when RSI is above 70 or 8% down",
                     {"buy": rule("rsi(close, 14) > 70", "RSI is above 70"),
                      "sell_when": rule("rsi(close, 14) < 30", "RSI is under 30"),
                      "stop_percent": figure(8, "8% down")}),
    "the lowest first": (f"{WHEN}RSI is under 30, lowest RSI first, sell 8% down",
                         {"first": rule("rsi(close, 14)", "lowest RSI first"),
                          "stop_percent": figure(8, "8% down")}),
    "a stop that follows": (f"{WHEN}RSI is under 30, sell when it falls 8% from its peak",
                            {"stop_percent": figure(8, "8%")}),
    "the shortest time": (f"{WHEN}RSI is under 30, hold for at least 20 days, then sell 5% up",
                          {"after_days": figure(20, "20 days"),
                           "target_percent": figure(5, "5% up")}),
    "whichever is later": (f"{WHEN}RSI is under 30, sell 8% down or after 20 days, whichever is "
                           "later", {"after_days": figure(20, "after 20 days"),
                                     "stop_percent": figure(8, "8% down")}),
    "a size as a risk": (f"{WHEN}RSI is under 30, sell 8% down. 10% in each",
                         {"risk_percent": figure(10, "10% in each"),
                          "stop_percent": figure(8, "8% down")}),
    "stop and target": (f"{WHEN}RSI is under 30, sell 8% down or 25% up",
                        {"stop_percent": figure(25, "25%"), "target_percent": figure(8, "8%")}),
    "the days of an average": (f"{WHEN}RSI is under 30 above its 200-day average, sell 8% down",
                               {"after_days": figure(200, "200-day"),
                                "stop_percent": figure(8, "8% down")}),
    "shares as a fee": (f"{WHEN}RSI is under 30, sell 8% down, at most 10 shares",
                        {"fee_per_order": figure(10, "at most 10 shares"),
                         "stop_percent": figure(8, "8% down")}),
    "a number to buy": ("Buy 10 shares of each Nifty 50 share when RSI is under 30, sell 8% down",
                        {"positions": figure(10, "10 shares of each"),
                         "stop_percent": figure(8, "8% down")}),
    "how far back": (f"{WHEN}RSI is under 30, best 6 month return first, sell 8% down",
                     {"first": rule("change(close, 126)", "best 6 month return first"),
                      "choose": {"every": "month", "words": "6 month"},
                      "stop_percent": figure(8, "8% down")}),
    "no futures": (f"{WHEN}RSI is under 30, sell 8% down. No futures.",
                   {"futures": {"name": "futures", "words": "futures"},
                    "stop_percent": figure(8, "8% down")}),
    "the days of the sale": (f"{WHEN}RSI is under 30 above the 20-day average, sell after 20 days "
                             "or 8% down",
                             {"buy": rule("rsi(close, 14) < 30 and close > sma(close, 20)",
                                          "RSI is under 30 above the 20-day average"),
                              "stop_percent": figure(8, "8% down")}),
    "a month until the sale": (f"{WHEN}RSI is under 30, sell after a month or 8% down",
                               {"stop_percent": figure(8, "8% down")}),
    "a fixed stop as one that follows": (
        f"{WHEN}RSI is under 30, sell 8% below the purchase price",
        {"trail_percent": figure(8, "8% below the purchase price")}),
    "a stop that follows as a target": (
        f"{WHEN}RSI is under 30, 8% trailing stop",
        {"target_percent": figure(8, "8% trailing stop")}),
    "a trailing stop in ATR as percent": (
        f"{WHEN}RSI is under 30, trail by 3 ATR", {"trail_percent": figure(3, "trail by 3 ATR")}),
    "a trailing stop as a fixed one in ATR": (
        f"{WHEN}RSI is under 30, trail by 3 ATR", {"stop_atr": figure(3, "3 ATR")}),
    "the longest time as the shortest": (
        f"{WHEN}RSI is under 30, sell 8% down or after 20 days",
        {"stop_percent": figure(8, "8% down"), "at_least_days": figure(20, "after 20 days")}),
    "the shortest time left out": (
        f"{WHEN}RSI is under 30, sell 8% down but hold at least 20 days",
        {"stop_percent": figure(8, "8% down")}),
    "the whole account for each share": (
        f"{WHEN}RSI is under 30, sell 8% down. I have 5 lakh in all",
        {"stop_percent": figure(8, "8% down"), "amount": figure(500000, "5 lakh")}),
    "a lakh as a thousand": (
        f"{WHEN}RSI is under 30, sell 8% down, 2 lakh in each",
        {"stop_percent": figure(8, "8% down"), "amount": figure(2000, "2 lakh in each")}),
    "a number of shares as money": (
        "Buy 100 shares of each Nifty 50 share when RSI is under 30, sell 8% down",
        {"stop_percent": figure(8, "8% down"), "amount": figure(100, "100 shares of each")}),
    "a lowest price as money": (
        f"{WHEN}RSI is under 30 and the price is above 500 rupees, sell 8% down",
        {"stop_percent": figure(8, "8% down"), "amount": figure(500, "500 rupees")}),
    "a limit as the money for each": (
        f"{WHEN}RSI is under 30, sell 8% down, at most 10% in one share",
        {"stop_percent": figure(8, "8% down"), "weight_percent": figure(10, "10% in one share")}),
    "the index rule on the share": (
        f"{WHEN}RSI is under 30, but only when Nifty itself is above its 200 day average, sell 8% "
        "down",
        {"buy": rule("rsi(close, 14) < 30 and close > sma(close, 200)",
                     "RSI is under 30, but only when Nifty itself is above its 200 day average"),
         "stop_percent": figure(8, "8% down")}),
    "the rule of the share on the index": (
        f"{WHEN}RSI is under 30 and the share is above its 200 day average, sell 8% down",
        {"only_when": rule("close > sma(close, 200)", "above its 200 day average"),
         "market": {"name": "NIFTY50", "words": "Nifty 50"}, "stop_percent": figure(8, "8% down")}),
    "the index turned round": (
        f"{WHEN}RSI is under 30, only when Nifty is above its 200 day average, sell 8% down",
        {"only_when": rule("close < sma(close, 200)",
                           "only when Nifty is above its 200 day average"),
         "market": {"name": "NIFTY50", "words": "Nifty"}, "stop_percent": figure(8, "8% down")}),
    "another index": (
        f"{WHEN}RSI is under 30, only when Bank Nifty is above its 200 day average, sell 8% down",
        {"only_when": rule("close > sma(close, 200)",
                           "only when Bank Nifty is above its 200 day average"),
         "market": {"name": "NIFTY50", "words": "Nifty 50"}, "stop_percent": figure(8, "8% down")}),
    "sell all as no purchase": (
        f"{WHEN}RSI is under 30, sell 8% down, sell everything when Nifty falls below its 200 day "
        "average",
        {"only_when": rule("close > sma(close, 200)",
                           "sell everything when Nifty falls below its 200 day average"),
         "market": {"name": "NIFTY50", "words": "Nifty"}, "stop_percent": figure(8, "8% down")}),
    "all words for the index": (
        f"{WHEN}RSI is under 30, sell 8% down or 25% up",
        {"index": {"name": "NIFTY50", "words": f"{WHEN}RSI is under 30, sell 8% down or 25% up"},
         "stop_percent": figure(8, "8% down")}),
}  # fmt: skip


@pytest.mark.parametrize("name", PLACED)
def test_a_figure_in_the_wrong_place_never_passes_in_silence(name) -> None:
    said, form = PLACED[name]
    made, faults = looked_at(said, **{"buy": RSI, **form})
    assert made is None and faults, "it goes back to the model once"
    made, faults = looked_at(said, last=True, **{"buy": RSI, **form})
    assert faults if made is None else made.doubts or made.unused


def test_what_was_left_out_without_a_figure_is_shown() -> None:
    names = [{"symbol": "INFY", "words": "Infosys"}, {"symbol": "TCS", "words": "TCS"}]
    made, _ = looked_at("Buy Infosys, TCS and Reliance when RSI is under 30, sell 8% down",
                        index=None, last=True, shares=names, buy=RSI,
                        stop_percent=STOP)  # fmt: skip
    assert "reliance" in " ".join(made.unused)
    made, _ = looked_at(f"{WHEN}RSI is under 30 and volume is rising, sell 8% down", buy=RSI,
                        last=True, stop_percent=STOP)  # fmt: skip
    assert "volume is rising" in " ".join(made.unused)
    # Here the RSI under 30 is what oversold means.
    made, _ = looked_at("Buy oversold Nifty 50 shares when RSI is under 30, sell 8% down", buy=RSI,
                        stop_percent=STOP)  # fmt: skip
    assert made.unused == []


INDEX = [
    ("Nifty Midcap 50", "NIFTYMIDCAP50", "NIFTY50", "IN"),
    ("Nifty Private Bank", "NIFTYPVTBANK", "NIFTYBANK", "IN"),
    ("Nifty 200", "NIFTY200", "NIFTY20", "IN"),
    ("Nifty Midcap 150", "NIFTYMIDCAP150", "NIFTYMIDCAP15", "IN"),
    ("Nifty Next 50", "NIFTYNEXT50", "NIFTY50", "IN"),
    ("Nifty Financial Services", "NIFTYFINSERV", "NIFTY50", "IN"),
    ("निफ्टी 50", "NIFTY50", "NIFTY500", "IN"), ("Dow Jones", "DOW30", "SP500", "US"),
    ("S&P", "SP500", "NASDAQ100", "US"), ("Nasdaq", "NASDAQ100", "SP500", "US"),
]  # fmt: skip


@pytest.mark.parametrize(("said", "right", "wrong", "market"), INDEX, ids=[i[0] for i in INDEX])
def test_an_index_is_the_one_that_was_named(said, right, wrong, market) -> None:
    text = f"Buy {said} shares when RSI is under 30, sell 8% down"
    form = {"buy": RSI, "stop_percent": STOP, "land": market}
    made, faults = looked_at(text, index={"name": right, "words": said}, **form)
    assert faults == [] and made.strategy.universe.index == right and not made.unused
    made, faults = looked_at(text, index={"name": wrong, "words": said}, last=True, **form)
    assert made is None and "the index" in faults[0]


SPOKEN = [
    ("that fell more than 5% today", "change(close, 1) < -5"),
    ("down more than 2% from the previous close", "change(close, 1) < -2"),
    ("which did not fall more than 5% in a month", "change(close, 21) >= -5"),
    ("which gained less than 2% in 5 days", "change(close, 5) < 2"),
    ("at a yearly high", "close >= highest(high, 252)"),
    ("after 3 lower closes in a row",
     "close < lag(close, 1) and lag(close, 1) < lag(close, 2) and lag(close, 2) < lag(close, 3)"),
    ("after three green days in a row",
     "close > open and lag(close, 1) > lag(open, 1) and lag(close, 2) > lag(open, 2)"),
    ("priced under Rs.500 with RSI below 40", "price < 500 and rsi(close, 14) < 40"),
    ("one and a half percent below their 20-day average", "close < sma(close, 20) * 0.985"),
    ("above their two hundred day average", "close > sma(close, 200)"),
    ("above 200dma", "close > sma(close, 200)"), ("above the 20EMA", "close > ema(close, 20)"),
    ("with a trailing 12 month return above 10%", "change(close, 252) > 10"),
    ("whose close is 2 standard deviations below the 20-day average", "zscore(close, 20) < -2"),
    ("whose RSI is not above 40", "rsi(close, 14) <= 40"),
    ("with RSI between 40 and 60", "rsi(close, 14) >= 40 and rsi(close, 14) <= 60"),
    ("above both the 50 and 200 day averages",
     "close > sma(close, 50) and close > sma(close, 200)"),
    ("from November to April when close is above the 50-day average",
     "(month() >= 11 or month() <= 4) and close > sma(close, 50)"),
    ("10% below the 52-week high", "close <= highest(high, 252) * 0.9"),
    ("that fell most over the past week", "rank(-change(close, 5)) <= 5"),
]  # fmt: skip


@pytest.mark.parametrize(("said", "buy"), SPOKEN, ids=[s[0] for s in SPOKEN])
def test_a_right_form_for_ordinary_words_raises_no_doubt(said, buy) -> None:
    start = "Buy the 5 Nifty 50 shares" if "rank" in buy else "Buy Nifty 50 shares"
    quotes = [start, said] if "rank" in buy else [said]
    made, faults = looked_at(f"{start} {said}, sell 8% down. 10% in each.", buy=rule(buy, *quotes),
                             **IN_ALL)  # fmt: skip
    assert faults == [] and made.unused == made.doubts == []


def test_a_fee_with_an_upper_end_and_a_description_in_hindi() -> None:
    said = f"{WHEN}RSI is under 30, sell 8% down. Fee ₹20 or 0.03% whichever is lower"
    fees = {"fee_per_order": figure(20, "₹20"), "fee_percent": figure(0.03, "0.03%")}
    made, faults = looked_at(said, buy=RSI, stop_percent=STOP, **fees)
    assert faults == [] and made.unused == []
    broker = made.strategy.costs.broker
    assert (float(broker.percent), float(broker.most), broker.flat) == (0.03, 20, None)

    said = "निफ्टी 50 के शेयर खरीदें जब RSI 30 से नीचे हो, 20 दिन बाद या 8% नीचे बेचें"
    index = {"name": "NIFTY50", "words": "निफ्टी 50"}
    for sign, is_right in (("<", True), (">", False)):
        made, faults = looked_at(said, index=index, buy=rule(f"rsi(close, 14) {sign} 30",
                                 "RSI 30 से नीचे हो"), after_days=figure(20, "20 दिन बाद"),
                                 stop_percent=figure(8, "8% नीचे"))  # fmt: skip
        assert bool(made) == is_right, faults


def test_no_form_ends_in_an_error_of_the_program() -> None:
    odd = "<".join(["1"] * 150)
    _, faults = looked_at("Buy Nifty 50 shares that look nice, sell 8% down", last=True,
                          buy=rule(odd, "look nice"), stop_percent=STOP)  # fmt: skip
    assert "characters" in faults[0]
    tiny = f"0.{'0' * 307}1% in each"
    made, _ = looked_at(f"{WHEN}RSI is under 30, sell 8% down. {tiny}", last=True, buy=RSI,
                        stop_percent=STOP, weight_percent=figure(1e-308, tiny))  # fmt: skip
    assert made.strategy.limits.positions <= 500
    # An empty "cannot" is a slip of the model and no reason to refuse the person or to ask again.
    made, faults = looked_at(f"{WHEN}RSI is under 30, sell 8% down", buy=RSI,
                             stop_percent=STOP,
                             cannot=[{"words": "", "why": "other"}])  # fmt: skip
    assert faults == [] and made.unused == []


# Without the model, more ways to say it. The first list must raise no doubt, the second one must.

RIGHT = [
    ("whose 14-day RSI drops below 30",
     "rsi(close, 14) < 30 and lag(rsi(close, 14), 1) >= 30"),
    ("whose RSI crosses above 30",
     "rsi(close, 14) > 30 and lag(rsi(close, 14), 1) <= 30"),
    ("when the price is at least 3% above the 20-day average",
     "close >= sma(close, 20) * 1.03"),
    ("when the price is more than 3% below the 20-day average",
     "close < sma(close, 20) * 0.97"),
    ("trading between the 50 day average and the 200 day average",
     "close < sma(close, 50) and close > sma(close, 200)"),
    ("that made a new 20-day low yesterday and closed higher today",
     "lag(close, 1) <= lag(lowest(low, 20), 1) and close > lag(close, 1)"),
    ("which rose over 10% in 3 months but fell more than 3% in the last week",
     "change(close, 63) > 10 and change(close, 5) < -3"),
    ("not lower than their 200-day average",
     "close >= sma(close, 200)"),
    ("when RSI is oversold, below 25",
     "rsi(close, 14) < 25"),
    ("with ATR under 3% of the price",
     "atr(14) / close * 100 < 3"),
    ("when volume is twice the 20 day average and the close is above the open",
     "volume_ratio(20) >= 2 and close > open"),
    ("when the 20-day EMA is rising and price is above it",
     "ema(close, 20) > lag(ema(close, 20), 1) and close > ema(close, 20)"),
    ("outperforming the Nifty by more than 5% over 6 months",
     "above_index(126) > 5"),
    ("that are up 10% or more in a month",
     "change(close, 21) >= 10"),
    ("that are down for 4 straight days",
     "close < lag(close, 1) and lag(close, 1) < lag(close, 2) and lag(close, 2) < lag(close, 3) "
     "and lag(close, 3) < lag(close, 4)"),
    ("if either RSI is under 30 or the close is under the 200-day average",
     "rsi(close, 14) < 30 or close < sma(close, 200)"),
    ("in the top 10 by 6 month return",
     "rank(change(close, 126)) <= 10"),
    ("except when the close is below the 200-day average, with RSI under 40",
     "close >= sma(close, 200) and rsi(close, 14) < 40"),
    ("jo 5 din mein 5% se zyada gire",
     "change(close, 5) < -5"),
    ("jab close 50 din ke average se neeche na ho aur RSI 40 se kam ho",
     "close >= sma(close, 50) and rsi(close, 14) < 40"),
]  # fmt: skip
WRONG = [
    ("trading between the 50 day average and the 200 day average",
     "close > sma(close, 50) and close > sma(close, 200)"),
    ("which rose over 10% in 3 months but fell more than 3% in the last week",
     "change(close, 63) > 10 and change(close, 5) > -3"),
    ("not lower than their 200-day average",
     "close < sma(close, 200)"),
    ("that are up 10% or more in a month",
     "change(close, 21) <= 10"),
    ("that are up 10% or more in a month",
     "change(close, 21) <= -10"),
    ("when the price is at least 3% above the 20-day average",
     "close >= sma(close, 20) * 0.97"),
    ("when the price is at least 3% above the 20-day average",
     "close <= sma(close, 20) * 1.03"),
    ("except when the close is below the 200-day average, with RSI under 40",
     "close < sma(close, 200) and rsi(close, 14) < 40"),
    ("outperforming the Nifty by more than 5% over 6 months",
     "above_index(126) < 5"),
    ("jo 5 din mein 5% se zyada gire",
     "change(close, 5) > 5"),
    ("when volume is twice the 20 day average and the close is above the open",
     "volume_ratio(20) >= 2 and close < open"),
    ("when volume is twice the 20 day average and the close is above the open",
     "volume_ratio(20) <= 2 and close > open"),
    ("whose close is above yesterday's high",
     "close < lag(high, 1)"),
    ("in the top 10 by 6 month return",
     "rank(change(close, 126)) > 10"),
]  # fmt: skip


@pytest.mark.parametrize(("said", "buy"), RIGHT)
def test_a_rule_that_says_the_same_is_taken_at_once(said, buy) -> None:
    text = f"Buy Nifty 50 shares {said}, sell 8% down. 10% in each."
    made, faults = looked_at(text, buy=rule(buy, said), **IN_ALL)
    assert faults == [] and made.doubts == made.unused == []


@pytest.mark.parametrize(("said", "buy"), WRONG)
def test_a_rule_that_says_something_else_is_doubted(said, buy) -> None:
    text = f"Buy Nifty 50 shares {said}, sell 8% down. 10% in each."
    made, faults = looked_at(text, buy=rule(buy, said), **IN_ALL)
    assert made is None and faults
