"""A choice instead of a refusal. The models here are scripted: no real one is asked."""

from __future__ import annotations

import copy
import json

import pytest

from finbuzz.models.contracts import Reply
from finbuzz.quant import formula, spec
from finbuzz.services.strategy import choose, readings, words, write

from .conftest import member
from .fakes import Fake
from .service_help import run_capability
from .strategy_words_check import FORMS, FREE, differs, outcome

LEAD = FREE["lead-golden-cross"]["words"]


def form(id: str, **changed: object) -> Reply:
    held = words.Draft.model_validate(copy.deepcopy(FORMS[id]) | changed).model_dump(mode="json")
    return Reply(text=json.dumps(held), data=held)


def asked(db, user, id: str, *chosen: str, script: tuple = (), **given) -> tuple[dict, Fake]:
    case = FREE[id]
    groq = Fake(*(script or [form(id) if id in FORMS else "no model was expected"]))
    given = {"words": case["words"], "market": case.get("market", "IN"), **given}
    run = run_capability(db, user, "strategy.from_words", given | {"chosen": list(chosen)},
                         groq=groq)  # fmt: skip
    return run, groq


def data(run: dict) -> dict:
    assert run["result"]["payload"], run["reason"]
    return run["result"]["payload"]["data"]


def rules(run: dict) -> spec.Strategy:
    assert data(run)["status"] == "rules", data(run)["points"]
    return spec.read(data(run)["strategy"])


def table(run: dict, title: str) -> list[list]:
    return next(t["rows"] for t in run["result"]["payload"]["tables"] if t["title"] == title)


# The forty, and the lead's five


@pytest.mark.parametrize("id", FREE)
def test_what_people_type_leads_to_rules_a_choice_or_a_reason(db, founder, id) -> None:
    case = FREE[id]
    run, groq = asked(db, founder, id)
    assert outcome(run) == case["out"], run["reason"] or data(run)
    assert len(groq.seen) == (id in FORMS), "the form is right the first time"
    if case["out"] == "rules":
        assert differs(case, data(run)["strategy"]) == []
    elif case["out"] == "choice":
        assert sorted(p["id"] for p in data(run)["points"]) == sorted(case["points"])
    else:
        assert words.WHY[case["why"]] in (run["reason"] or data(run)["reason"])


CHOICES = [id for id, case in FREE.items() if case["out"] == "choice"]
TYPED = {"percent": "8", "days": "20 days", "money": "₹25,000", "symbols": "infy, TCS"}


@pytest.mark.parametrize("id", CHOICES)
def test_every_reading_of_every_point_can_be_pressed(db, founder, id) -> None:
    """Whatever is pressed, code makes rules of it, and never asks a model again."""
    run, _ = asked(db, founder, id)
    points = data(run)["points"]
    rounds = max(len(p["choices"]) for p in points)
    for n in range(rounds):
        lines, says = [], []
        for point in points:
            choice = point["choices"][n % len(point["choices"])]
            lines.append(f"{point['id']}: {choice['id']} {TYPED.get(choice['needs'], '')}".strip())
            says.append(choice["says"])
        done, groq = asked(db, founder, id, *lines)
        made = rules(done)
        assert groq.seen == [] and data(done)["chosen"] == lines
        for name in made.signals:
            assert readings.by_name(name)
        told = [r for r in table(done, "Your words and what was made of them")
                if r[2].startswith("you chose: ")]  # fmt: skip
        assert len(told) == len(points)


# One press


def test_a_press_puts_in_the_reading_by_code_and_shows_the_finished_rules(db, founder) -> None:
    run, groq = asked(db, founder, "lead-golden-cross")
    seen = run["result"]["payload"]
    assert run["result"]["status"] == "partial" and run["result"]["reason_code"] == "open_points"
    assert len(groq.seen) == 1 and data(run)["strategy"] is None
    assert "read by a model" in data(run)["made_how"]  # The page would say "not by a model".
    [cross, sell] = data(run)["points"]
    assert cross["words"] == "golden cross" and not cross["may_leave"]  # Nothing would be left.
    assert [c["id"] for c in cross["choices"]] == ["50-over-200", "20-over-50", "ema-50-over-200"]
    [one, two, *_] = [c["says"] for c in cross["choices"]]
    assert "over 50 days is above" in one and "over 20 days is above" in two
    # What stands so far is said, with the open word by its name.
    so_far = [r[0] for r in table(run, "The strategy so far")]
    assert so_far[0].startswith("Looks at TATAMOTORS")
    assert "Buys at the opening of the next trading day when “golden cross”." in so_far
    assert not [line for line in so_far if line.startswith("Sells")]
    assert "nothing was chosen for you" in seen["headline"]
    # A plain client reads what to write.
    [first, *_] = [t for t in seen["tables"] if t["title"].startswith("Golden cross")]
    assert first["rows"][0][-1] == "golden-cross: 50-over-200"

    done, groq = asked(db, founder, "lead-golden-cross", "golden-cross: 20-over-50", "sell: stop 8")
    made = rules(done)
    assert groq.seen == [] and "read by a model" in data(done)["made_how"]
    assert made.enter == "golden_cross" and made.exit.stop_percent == 8 and not made.exit.when
    assert made.signals == {"golden_cross": formula.tidy(
        "sma(close, 20) > sma(close, 50) and "
        "lag(sma(close, 20), 1) <= lag(sma(close, 50), 1)")}  # fmt: skip
    rows = table(done, "Your words and what was made of them")
    assert [r for r in rows if r[2].startswith("you chose: 20 days over 50 days. ")]
    assert ["When to sell", "nothing", "you chose: A fixed stop, 8%. Sells when the price falls "
            "this far below the price paid"] in rows  # fmt: skip


def test_the_opposite_of_the_rule_to_buy_is_said_for_each_reading(db, founder) -> None:
    run, _ = asked(db, founder, "lead-golden-cross")
    [opposite, *_] = data(run)["points"][1]["choices"]
    assert opposite["id"] == "opposite" and set(opposite["says_by"]) == {
        "golden-cross:50-over-200", "golden-cross:20-over-50", "golden-cross:ema-50-over-200"
    }  # fmt: skip
    for reading, when in (("50-over-200", "sma(close, 50) < sma(close, 200)"),
                          ("ema-50-over-200", "ema(close, 50) < ema(close, 200)")):  # fmt: skip
        done, _ = asked(db, founder, "lead-golden-cross", f"golden-cross: {reading}",
                        "sell: opposite")  # fmt: skip
        assert rules(done).exit.when == when
        # The sentence on the button is the sentence of the finished rules.
        said = opposite["says_by"][f"golden-cross:{reading}"]
        assert f"{said}.".replace("Sells at the next opening", "") in " ".join(
            line.replace("Sells at the opening of the next trading day", "")
            for line in data(done)["says"]
        )


def test_half_an_answer_leaves_the_rest_open(db, founder) -> None:
    run, groq = asked(db, founder, "lead-golden-cross")
    run, groq = asked(db, founder, "lead-golden-cross", "golden-cross: 20-over-50")
    assert outcome(run) == "choice" and groq.seen == []
    assert [p["id"] for p in data(run)["points"]] == ["sell"]
    # The opposite of something that is not chosen yet cannot be made.
    run, _ = asked(db, founder, "lead-golden-cross", "sell: opposite")
    assert [p["id"] for p in data(run)["points"]] == ["golden-cross", "sell"]


def test_a_word_can_be_left_out_and_is_shown_as_not_used(db, founder) -> None:
    run, _ = asked(db, founder, "quality-large-caps", "large-companies: nifty-50",
                   "uptrend: over-200-days", "unclear: leave-out", "hold-long: a-year")  # fmt: skip
    made = rules(run)
    assert made.exit.after_days == 252 and made.universe.index == "NIFTY50"
    assert data(run)["left_out"] == ["quality"]
    run, _ = asked(db, founder, "lead-midcaps", "mid-companies: nifty-midcap-150",
                   "more-volume: leave-out", "equal-money: fixed-sum 25000")  # fmt: skip
    made = rules(run)
    assert "volume" not in made.enter and made.signals == {} and made.size.amount == 25000
    # A word that the whole purchase stands on cannot be left out.
    run, _ = asked(db, founder, "lead-golden-cross", "golden-cross: leave-out", "sell: stop 8")
    assert run["result"]["payload"] is None and "golden-cross has no reading" in run["reason"]


def test_words_that_change_nothing_never_stop_a_strategy(db, founder) -> None:
    cannot = [{"words": "SIP type strategy", "why": "other"}]
    script = (form("lead-sip", left_over=[], cannot=cannot),)
    run, groq = asked(db, founder, "lead-sip", script=script)
    assert outcome(run) == "rules" and len(groq.seen) == 1
    assert "sip type strategy" in data(run)["unused"]


def test_a_reading_that_a_model_chose_by_itself_is_asked_about(db, founder) -> None:
    """The worst fault is a rule that nobody chose and nobody is told of."""
    cross = readings.get("golden-cross").options[0].gives
    script = (form("lead-golden-cross", buy={"rule": cross, "words": ["golden cross"]}),)
    run, groq = asked(db, founder, "lead-golden-cross", script=script)
    assert [p["id"] for p in data(run)["points"]] == ["golden-cross", "sell"]
    assert len(groq.seen) == 1
    # One that is in no list goes back, and is refused when it comes again.
    odd = {"rule": "ema(close, 9) > ema(close, 21)", "words": ["golden cross"]}
    run, groq = asked(
        db, founder, "lead-golden-cross", script=(form("lead-golden-cross", buy=odd),)
    )
    assert run["result"]["payload"] is None and len(groq.seen) == 2
    # An index for "midcap" is a choice as well.
    script = (form("lead-midcaps", index={"name": "NIFTYMIDCAP150", "words": "Midcap stocks"}),)
    run, groq = asked(db, founder, "lead-midcaps", script=script)
    assert "mid-companies" in [p["id"] for p in data(run)["points"]] and len(groq.seen) == 1


# A real no


def test_a_short_sale_is_a_no_with_what_can_be_tested(db, founder) -> None:
    run, _ = asked(db, founder, "lead-short")
    seen = run["result"]["payload"]
    assert data(run)["status"] == "no" and data(run)["strategy"] is None
    assert data(run)["reason"] == words.WHY["short_or_options"]
    assert seen["headline"].startswith("A short sale cannot be tested here")
    [bet, sell] = data(run)["points"]
    assert "opposite bet" in bet["choices"][0]["says"]
    run, _ = asked(db, founder, "lead-short", "opposite-bet: buy-instead", "sell: days 10")
    made = rules(run)
    assert made.enter == "close < sma(close, 20)" and made.exit.after_days == 10
    assert run["result"]["payload"]["headline"].startswith("This is the opposite bet")
    # A stop and a target change sides with the bet, and the button says so.
    changed = {"stop_percent": {"value": 5, "words": "sl 5%"},
               "target_percent": {"value": 10, "words": "target 10%"}}  # fmt: skip
    words_ = "I want to short Reliance when it falls below 20 DMA, sl 5%, target 10%"
    run, _ = asked(db, founder, "lead-short", script=(form("lead-short", **changed),), words=words_)
    [bet] = data(run)["points"]
    assert (
        "the stop below the price paid and the target above the price paid"
        in (bet["choices"][0]["says"])
    )
    # Without a form that can be used the plain reason is left.
    none = words.Draft(cannot=[{"words": "short", "why": "short_or_options"}])
    script = (Reply(text="", data=none.model_dump(mode="json")),)
    run, _ = asked(db, founder, "lead-short", script=script)
    assert run["result"]["payload"] is None and words.WHY["short_or_options"] in run["reason"]


def test_a_monthly_purchase_of_one_share_is_refused_in_plain_words(db, founder) -> None:
    script = (form("monthly-into-itc", cannot=[]),)
    run, _ = asked(db, founder, "monthly-into-itc", script=script)
    assert run["result"]["payload"] is None and words.WHY["buying_again"] in run["reason"]


# What was typed

BAD = {
    "golden cross 50": "is no choice", "gap: up": "is not open", "sell: stop": "not one figure",
    "sell: stop -8": "below zero", "sell: stop 8 or 9": "not one figure",
    "sell: stop 120": "cannot be used", "sell: days 2.5": "cannot be used",
    "sell: later": "has no reading", "sell: opposite 5": "takes no figure",
    "sell: stop 8 atr": "not one figure", "sell: days 0": "cannot be used",
}  # fmt: skip


@pytest.mark.parametrize("line", BAD)
def test_a_choice_that_cannot_be_read_is_named(db, founder, line) -> None:
    asked(db, founder, "lead-golden-cross")
    run, groq = asked(db, founder, "lead-golden-cross", "golden-cross: 50-over-200", line)
    assert run["result"]["payload"] is None and BAD[line] in run["reason"], run["reason"]
    assert run["status"] == "failed" or run["result"]["reason_code"]


def test_figures_are_read_as_people_type_them() -> None:
    def value(line: str, needs: str):
        [(_, (_, typed))] = choose.taken([line]).items()
        point = choose.Point("sell", "", "when to sell", "?", ())
        return choose._typed(point, choose.Choice("x", "X", "", "", needs), typed, "IN")[0]

    for typed, right in (("8", 8), ("8%", 8), ("7.5 %", 7.5), ("8 percent", 8)):
        assert value(f"sell: stop {typed}", "percent") == right
    for typed, right in (("20", 20), ("20 days", 20), ("2 months", 42), ("6 weeks", 30)):
        assert value(f"sell: days {typed}", "days") == right
    for typed, right in (("25000", 25000), ("₹25,000", 25000), ("25k", 25000), ("1 lakh", 100000),
                         ("Rs 1,00,000", 100000)):  # fmt: skip
        assert value(f"equal-money: fixed-sum {typed}", "money") == right


# Whose form it is


def test_the_form_of_somebody_else_is_never_read(db, founder, settings, owner) -> None:
    asked(db, founder, "lead-golden-cross")
    other = member(settings, owner, "other@finbuzz.local")
    lines = ("golden-cross: 50-over-200", "sell: stop 8")
    _, groq = asked(db, other, "lead-golden-cross", *lines)
    assert len(groq.seen) == 1  # Their own model call, because they have no form of these words.
    # And a changed description is another one.
    _, groq = asked(db, founder, "lead-golden-cross", *lines, words=f"{LEAD} please",
                    script=(form("lead-golden-cross"),))  # fmt: skip
    assert len(groq.seen) == 1


def test_a_press_goes_to_the_form_that_was_on_the_page(db, founder) -> None:
    """The same words were worked out twice, and the model filled in two forms. The older page is
    still open."""
    older, _ = asked(db, founder, "lead-golden-cross")
    other = form("lead-golden-cross", shares=[{"symbol": "TATASTEEL", "words": "tata motors"}])
    newer, _ = asked(db, founder, "lead-golden-cross", script=(other,))
    lines = ("golden-cross: 50-over-200", "sell: stop 8")
    marks = [data(run)["form"] for run in (older, newer)]
    assert marks[0] != marks[1]
    for mark, share in zip(marks, ("TATAMOTORS", "TATASTEEL"), strict=True):
        run, groq = asked(db, founder, "lead-golden-cross", *lines, f"form: {mark}")
        assert rules(run).universe.symbols == [share] and groq.seen == []
    # A form that is not there is said, and no model fills in another one behind their back.
    run, groq = asked(db, founder, "lead-golden-cross", *lines, "form: 0123456789")
    assert run["result"]["payload"] is None and "not kept any more" in run["reason"]
    assert groq.seen == []


def test_a_choice_without_an_earlier_run_works_too(db, founder) -> None:
    """A workflow or an outside app can send words and choices together."""
    run, groq = asked(db, founder, "both-crosses", "golden-cross: 50-over-200",
                      "death-cross: 50-under-200")  # fmt: skip
    assert rules(run).exit.when == "death_cross" and len(groq.seen) == 1


def test_a_choice_that_fits_nothing_makes_no_second_question(db, founder) -> None:
    script = (form("lead-golden-cross", at_least_days={"value": 5, "words": "tata motors"}),)
    _, groq = asked(db, founder, "lead-golden-cross", script=script)
    assert len(groq.seen) == 2  # The form was wrong, and the choice is never the reason.


# Points that do not come from a word


def look(said: str, **held):
    draft = words.Draft.model_validate({"index": {"name": "NIFTY50", "words": "nifty 50"}, **held})
    return write._made(draft, write.WordsInput(words=said), last=True)


def rule(text: str, *quotes: str) -> dict:
    return {"rule": text, "words": list(quotes)}


def test_a_day_or_a_fall_is_only_open_when_the_words_leave_it_open() -> None:
    days = {"after_days": {"value": 5, "words": "sell after 5 days"}}
    for said, quote, text, open_ in (
        ("buy nifty 50 stocks on friday", "on friday", "weekday() == 5", ["weekday"]),
        ("buy nifty 50 stocks at friday close", "at friday close", "weekday() == 5", []),
        ("buy nifty 50 stocks that fell 5%", "fell 5%", "change(close, 1) <= -5", ["fall"]),
        ("buy nifty 50 stocks that fell 5% in a day", "fell 5% in a day",
         "change(close, 1) <= -5", []),
        ("buy nifty 50 stocks that rose 3%", "rose 3%", "change(close, 1) >= 3", ["rise"]),
    ):  # fmt: skip
        made, faults = look(f"{said}, sell after 5 days", buy=rule(text, quote), **days)
        assert made, faults
        assert [p.id for p in made.points] == open_, said


def test_a_rise_since_the_purchase_is_a_target_and_no_rule_of_one_day() -> None:
    said = "buy nifty 50 stocks when rsi below 30, 5% badhe to becho"
    made, faults = look(said, buy=rule("rsi(close, 14) < 30", "rsi below 30"),
                        sell_when=rule("change(close, 1) >= 5", "5% badhe to becho"))  # fmt: skip
    assert made is None and "use target_percent" in faults[0]


def test_a_reading_on_the_index_uses_only_its_closes() -> None:
    said = "buy nifty 50 stocks when rsi below 30 only when nifty in uptrend, sell after 5 days"
    made, faults = look(
        said, buy=rule("rsi(close, 14) < 30", "rsi below 30"),
        only_when=rule("uptrend", "only when nifty in uptrend"),
        market={"name": "NIFTY50", "words": "nifty"},
        after_days={"value": 5, "words": "sell after 5 days"},
    )  # fmt: skip
    assert made, faults
    [point] = made.points
    assert [c.id for c in point.choices] == ["over-200-days", "50-over-200"] and point.may_leave


def test_hold_long_beside_another_sale_is_shown_as_not_used() -> None:
    said = "buy nifty 50 stocks when rsi below 30 and hold long, sl 8%"
    made, faults = look(said, buy=rule("rsi(close, 14) < 30", "rsi below 30"),
                        stop_percent={"value": 8, "words": "sl 8%"})  # fmt: skip
    assert made and "hold long" in made.unused and not made.points
