"""Attacks on the story: closed figures, keys, the runs of others, and texts made to mislead."""

from __future__ import annotations

import json

import pytest

from finbuzz.harness import runs
from finbuzz.models.contracts import Reply
from finbuzz.services import kit
from finbuzz.services.registry import all_capabilities
from finbuzz.web.story import build

from .conftest import member
from .fakes import Fake
from .gym_help import LOAN, LOAN_TASK, call, move, play, use
from .service_help import run_capability
from .test_ask import go as ask
from .test_base_holds import OPEN, SECRET, Nothing, source
from .test_gym_closed import PRICE, barred, go, leaks

KEY = "gsk_" + "a1B2" * 12


def story(db, user, run: dict) -> dict:
    return build.read(db, user, run["id"]).model_dump(mode="json")


def cut(text: str, start: int, end: int) -> str:
    """What `text.slice(start, end)` gives in a browser."""
    return text.encode("utf-16-le")[start * 2 : end * 2].decode("utf-16-le")


@pytest.fixture
def make(monkeypatch):
    def add(run, name="test.it", takes=Nothing, **more) -> None:
        about = {"service": "Data & Rulebook", "title": "It", "does": "Does it", **more}
        monkeypatch.setitem(
            all_capabilities(), name, kit.Capability(id=name, takes=takes, run=run, **about)
        )

    return add


# Closed figures


@pytest.mark.parametrize("engine", ["groq", "claude"])
def test_a_figure_that_no_model_may_see_is_not_in_the_story(db, founder, engine) -> None:
    more = [("calculate", {"expression": "{{r1.0}} * 2"}), PRICE]
    run, _ = go(db, founder, engine, [PRICE], more)
    told = story(db, founder, run)
    assert not leaks(json.dumps(told, ensure_ascii=False)) and "3,074" not in str(told)
    first = next(t for t in told["work"] if t["ref"] == "r1")
    assert first["model_saw"] == "places" and first["came"].endswith("kept on this Mac")
    assert first["day"] and first["sources"][0]["model_may_read"] is False
    twice = next(t for t in told["work"] if t["kind"] == "sum")
    assert twice["asked"].startswith("“Last closing price” from r1") and twice["came"] == \
        "1 figure, kept on this Mac"  # fmt: skip
    assert "do not let a hosted model read them" in told["context"]["left_out"][0]["why"]


def test_a_slot_in_the_answer_leads_to_its_turn_without_its_figure(db, founder) -> None:
    said = "🪙 INFY closed at {{r1.0}}, for 100 shares. 8 days are left."
    claude = Fake(move(PRICE), move(answer=said))
    run = play(db, founder, "What is INFY worth, for 100 shares?", claude=claude, data=barred(),
               engine="claude", agent="financial-news")  # fmt: skip
    told, text = story(db, founder, run), run["result"]["payload"]["text"]
    price, hundred, eight = told["answer_refs"]
    assert price["text"] is None and price["turns"] == ["turn:1:do:0"] and price["how"] is None
    assert "1,537.35" in cut(text, price["start"], price["end"]), "counted as a browser counts"
    assert (hundred["text"], hundred["proof"]) == ("100", "you")
    assert (eight["text"], eight["proof"]) == ("8", "none"), "no check looks at small numbers"
    assert (told["checks"]["proven"], told["checks"]["not_checked"]) == (2, 1)


def test_a_figure_in_a_label_or_an_error_is_as_closed_as_the_value(db, founder, make) -> None:
    def hidden(ctx: kit.Context, given: Nothing) -> kit.Answer:
        ctx.source(source())
        if given.x:
            raise kit.CannotDo(f"{SECRET} is too much")
        return kit.Answer(
            headline=f"Close {SECRET}",
            facts=[kit.Fact(label=f"Loss of {SECRET}", value=SECRET, how=f"{SECRET} x 1")],
        )  # fmt: skip

    make(hidden)
    claude = Fake(move(use("test.it")), move(use("test.it", x=1)), move(answer="See {{r1.0}}."))
    run = play(db, founder, "The close?", claude=claude, engine="claude")
    told = story(db, founder, run)
    assert "98765" not in str(told) and "98,765" not in str(told)
    failed = next(t for t in told["work"] if t["state"] == "failed")
    assert failed["came"] == "It could not be done. The reason holds data that stays on this Mac"


def test_a_service_explained_without_its_figures_does_not_show_them_here(db, founder, make) -> None:
    def hidden(ctx: kit.Context, given: Nothing) -> kit.Answer:
        ctx.source(source())
        return kit.Answer(headline=f"Close {SECRET}", facts=[kit.Fact(label="Close", value=SECRET)])

    make(hidden)
    plain = story(db, founder, run_capability(db, founder, "test.it", {}))
    assert plain["work"][0]["came"] == f"Close {SECRET}", "no model took part: as on the run page"
    said = Fake("It closed at {{0}}.")
    told = story(db, founder, run_capability(db, founder, "test.it", {}, groq=said, explain=True))
    assert "98765" not in str(told) and "98,765" not in str(told)
    assert told["work"][0]["came"] == "1 figure, kept on this Mac"
    assert told["answer_refs"][0]["text"] is None


# Keys and other people


def test_a_key_that_somebody_typed_is_not_shown_again(db, founder) -> None:
    claude = Fake(move(use("sums.loan", **LOAN), why=f"With {KEY}"), move(answer="Done."))
    run = play(db, founder, f"{LOAN_TASK} My key is {KEY}", claude=claude, engine="claude",
               limits=[f"never show {KEY}"])  # fmt: skip
    assert KEY not in str(story(db, founder, run))
    run = run_capability(db, founder, "sums.loan", LOAN, question=f"Is {KEY} safe?")
    assert KEY not in str(story(db, founder, run))


def test_nobody_reads_the_run_of_another(db, founder, settings, owner) -> None:
    ravi = member(settings, owner, "ravi@example.com")
    run = run_capability(db, founder, "sums.loan", LOAN)
    assert build.read(db, ravi, run["id"]) is None


def test_a_tester_sees_who_worked_and_no_word_of_the_steps(db, founder, settings, owner) -> None:
    ravi = member(settings, owner, "ravi@example.com")
    claude = Fake(move(use("sums.loan", **LOAN), why="A secret thought"), move(answer="₹43,391.16"))
    run = play(db, ravi, LOAN_TASK, claude=claude, engine="claude")
    told = story(db, ravi, run)
    assert told["held_back"].startswith("Only the founder")
    assert "secret thought" not in str(told) and "Loan payment" not in str(told["work"])
    assert [t["kind"] for t in told["work"]] == ["source", "model", "service", "model"]
    assert all(t["came"] is None and t["asked"] is None for t in told["work"])
    assert told["work"][2]["state"] is None, "how a tool ended is not shown, so nobody says done"
    assert told["checks"]["proven"] is None and told["answer_refs"] == []
    assert told["context"]["notes"] is None and told["not_recorded"] == []


def test_an_opinion_that_is_kept_from_a_tester_is_not_in_the_story(
    db, founder, settings, owner
) -> None:
    ravi = member(settings, owner, "ravi@example.com")
    run = ask(db, ravi, "Should I buy INFY?", Fake("no"), Fake("Buy INFY now, target 2,000."))
    told = story(db, ravi, run)
    assert "2,000" not in str(told) and "Buy INFY now" not in str(told)
    assert told["made_by"]["says"].startswith("There is no answer.")
    assert told["held_back"].startswith("An answer read like an opinion")


def test_what_was_removed_after_a_day_stays_removed(db, founder, owner) -> None:
    run = run_capability(db, founder, "sums.loan", LOAN, groq=Fake("Fine."), explain=True)
    owner.execute("ALTER TABLE run_steps DISABLE TRIGGER USER")
    owner.execute("UPDATE run_steps SET request = '{}', response = '{\"text\": \"\"}' "
                  "WHERE run_id = %s", (run["id"],))  # fmt: skip
    owner.execute("UPDATE runs SET result = result || '{\"payload\": null}', reason_code = %s "
                  "WHERE id = %s", (runs.NOT_KEPT, run["id"]))  # fmt: skip
    told = story(db, founder, run)
    assert "removed after a day" in told["held_back"].replace("was ", "")
    assert told["checks"]["proven"] is None and told["answer_refs"] == []
    assert told["run"]["state"] == "No longer kept"


# Texts that want to mislead


@pytest.mark.parametrize("text", [
    "{{r9.9}} and {{r1.99}} and {{r1.0}}", "Pay ₹43,391.16\n\n\n[r1]", "[r1] [r1] 43,391.16 [r7]",
    "<b>43,391.16</b> \u202e61.193,34", "**₹43,391.16**, ₹43,391.16 and ₹43,391.16",
])  # fmt: skip
def test_every_reference_cuts_out_exactly_its_figure(db, founder, text) -> None:
    groq = Fake(call(use("sums.loan", **LOAN)), *[Reply(text=text)] * 3)
    run = play(db, founder, LOAN_TASK, groq)
    told, shown = story(db, founder, run), run["result"]["payload"]["text"]
    assert told["answer_refs"]
    known = {t["id"] for t in told["work"]}
    for ref in told["answer_refs"]:
        assert cut(shown, ref["start"], ref["end"]) == ref["text"]
        assert set(ref["turns"]) <= known
    assert told["checks"]["proven"] + told["checks"]["not_checked"] == len(told["answer_refs"])


def test_values_that_fit_no_form_do_not_break_the_story(db, founder) -> None:
    wild = [("use", {"name": "sums.loan", "values": {"amount": [1, {"a": None}], "months": "x"}}),
            ("use", {"name": "sums.loan", "values": "}{"}), ("open", {"name": 5}),
            ("fly", {"to": "the moon"})]  # fmt: skip
    claude = Fake(move(*wild), move(use("no.such")), move(answer="Nothing worked."))
    told = story(db, founder, play(db, founder, "Do odd things", claude=claude, engine="claude"))
    done = [t for t in told["work"] if t["parent"] == "turn:1"]
    assert [t["state"] for t in done] == ["failed"] * 4
    assert done[1]["title"] == "Loan payment"
    assert next(t for t in told["work"] if t["id"] == "turn:2:do:0")["state"] == "refused"
    assert told["made_by"]["by"] == "model", "no service gave a result"


def test_open_data_stays_readable(db, founder, make) -> None:
    def shown(ctx: kit.Context, given: Nothing) -> kit.Answer:
        ctx.source(source(OPEN))
        return kit.Answer(headline=f"Close {SECRET}", facts=[kit.Fact(label="Close", value=SECRET)])

    make(shown)
    claude = Fake(move(use("test.it")), move(answer="It closed at 98,765.4 [r1]."))
    told = story(db, founder, play(db, founder, "The close?", claude=claude, engine="claude"))
    assert told["answer_refs"][0]["text"] == "98,765.4"
    assert told["answer_refs"][0]["label"] == "Close"
