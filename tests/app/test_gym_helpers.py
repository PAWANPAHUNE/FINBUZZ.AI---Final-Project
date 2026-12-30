"""Helpers: few, one level deep, never more rights than the agent that asked."""

from __future__ import annotations

import json

import pytest

from finbuzz.agents.profiles import all_profiles
from finbuzz.gym import run as gym
from finbuzz.gym.finder import Finder
from finbuzz.harness.engine import Run
from finbuzz.models import prompts
from finbuzz.services import kit
from finbuzz.services.registry import all_capabilities
from finbuzz.skills.library import Library

from .fakes import Fake
from .gym_help import LOAN, LOAN_TASK, go_on, held, move, play, text, use
from .test_base_holds import OPEN, SECRET, Nothing, source

LEAD = "master-orchestrator"


@pytest.fixture
def specialist(monkeypatch):
    def add(**more) -> None:
        about = {"id": "loan-expert", "name": "Loan Expert", "does": "Knows loans", **more}
        made = all_profiles()[LEAD].model_copy(update=about)
        monkeypatch.setitem(all_profiles(), "loan-expert", made)
        monkeypatch.setitem(prompts.SEEDS, "agent.loan-expert", "You know loans.")

    add()
    return add


@pytest.fixture
def make(monkeypatch):
    def add(run, name="test.it", takes=Nothing, **more) -> None:
        about = {"service": "Data & Rulebook", "title": "It", "does": "Does it", **more}
        monkeypatch.setitem(
            all_capabilities(), name, kit.Capability(id=name, takes=takes, run=run, **about)
        )

    return add


def ask(task: str = LOAN_TASK, agent: str = "loan-expert") -> tuple[str, dict]:
    return "helper", {"agent": agent, "task": task}


def helped(run: dict) -> list[dict]:
    return [s["response"]["told"] for s in run["steps"] if s["name"] == "helper"]


def deep(db, user, task, *script) -> tuple[dict, Fake]:
    claude = Fake(*script)
    return play(db, user, task, claude=claude, effort="deep"), claude


def test_a_helper_works_alone_and_brings_back_results(db, founder, specialist) -> None:
    run, claude = deep(
        db, founder, f"{LOAN_TASK} PARENT-ONLY", move(ask()), move(use("sums.loan", **LOAN)),
        *[move(answer="It is ₹43,391.16 [h1.r1], or 77,777.")] * 3,
        move(answer="₹43,391.16 [h1.r1]."),
    )  # fmt: skip

    assert run["status"] == "done", run["reason"]
    assert text(run) == "₹43,391.16 [h1.r1]."
    [told] = helped(run)
    assert "77,777" not in told["says"] and told["numbers_removed"] == 1
    assert told["results"][0]["ref"] == "h1.r1"
    assert [p["step"] for p in held(run)["parts"]] == ["h1.r1"]
    inside = [json.dumps(r.messages, ensure_ascii=False) for _, r in claude.seen[1:3]]
    assert not any("PARENT-ONLY" in one for one in inside), "a clean context"
    assert "- helper:" in claude.seen[0][1].system
    assert "- helper:" not in claude.seen[1][1].system, "one level deep"
    assert held(run)["calls"] == 6, "its calls count for the whole task"


def test_a_helper_needs_no_name(db, founder) -> None:
    """In a real run the model never learned an id, so it never got the help it asked for."""
    grow = {"monthly": 10_000, "yearly_return": 11, "months": 180}
    run, _ = deep(
        db, founder, "A loan and a monthly investment",
        move(("helper", {"task": "What do ₹10,000 a month grow to in 180 months at 11% a year?"})),
        move(use("sums.sip", **grow)), move(answer="Done [h1.r1]."), move(answer="Done [h1.r1]."),
    )  # fmt: skip

    [told] = helped(run)
    assert told["agent"] in all_profiles() and told["results"][0]["ref"] == "h1.r1", told


PICKS = [
    ("Which chart levels held in the last year for one stock, and how was the volume?",
     {"technical-analysis", "swing-trading"}),
    ("What do the Greeks of this call say, and what do I lose if it ends worthless?", {"options"}),
    ("How safe is the dividend of this company and how did it grow?", {"dividend-investment"}),
    ("How much margin does one index futures contract need?", {"futures"}),
    ("Did foreign funds buy or sell in the last weeks?", {"institutional-intelligence"}),
    ("What did inflation and the policy rate do this year?", {"macroeconomic"}),
    ("How many shares can I buy when my stop is five percent away?",
     {"risk-management", "swing-trading"}),
    ("Which industry leads the market now and which one falls behind?",
     {"sector-intelligence", "market-intelligence"}),
    ("Do these two bank shares move together, and is the gap wide now?", {"statistical-arbitrage"}),
    ("Read the yearly accounts of one company and say what does not fit.", {"equity-research"}),
    ("What was reported about this company yesterday?", {"financial-news", "equity-research"}),
    ("Which mistakes do I repeat in my closed trades?", {"performance-coach", "trade-journal"}),
]  # fmt: skip


FRESH = [
    ("What happens to a covered call if the share jumps ten percent?", {"options"}),
    ("What does it cost to hold a gold futures position overnight?", {"futures"}),
    ("How much tax is taken from what the company pays out to me?", {"dividend-investment"}),
    ("Are mutual funds adding to this share?", {"institutional-intelligence"}),
    ("When does this company report next, and what did the price do the last three times?",
     {"earnings-intelligence"}),
    ("Is the whole market tired after this long climb?", {"market-intelligence"}),
    ("Would this exact rule have made money since 2015?",
     {"backtesting", "strategy-reviewer", "strategy-designer"}),
    ("Find all companies with little debt and high return on capital.", {"stock-screening"}),
    ("How is bitcoin doing against the other coins?", {"crypto-intelligence"}),
    ("How far has my portfolio moved from the weights I wanted?",
     {"portfolio-management", "portfolio-construction"}),
    ("Draw three ways the election could turn out for banks.", {"scenario-analyst"}),
    ("What is my worst loss if everything I own falls together?", {"risk-management"}),
]  # fmt: skip


@pytest.mark.parametrize("tasks", [PICKS, FRESH], ids=["first", "second"])
def test_the_picked_specialist_mostly_fits(db, founder, tasks) -> None:
    """Both lists were written before their first run. Misses in them then led to a simpler rule."""
    finder, lead = Finder(Library(db, founder.tenant_id)), all_profiles()[LEAD]
    picked = [(task[:40], finder.specialist(task, lead), good) for task, good in tasks]
    missed = [(task, got) for task, got, good in picked if got not in good]
    assert len(missed) <= 3, "\n".join(map(str, missed))


def test_there_are_no_helpers_unless_the_effort_is_deep(db, founder, specialist) -> None:
    run = play(db, founder, "x y z", claude=Fake(move(ask()), move(answer="No.")), engine="claude")
    assert "no tool called helper" in helped(run)[0]["error"]


def test_at_most_three(db, founder, specialist) -> None:
    done = move(answer="Nothing found.")
    run, _ = deep(
        db, founder, "Do much", move(*[ask(f"Part {n}") for n in "abcd"]), done, done, done,
        move(answer="Done."),
    )  # fmt: skip
    assert ["error" in t for t in helped(run)] == [False, False, False, True]


def test_a_helper_has_no_more_rights_than_the_one_who_asks(
    db, founder, specialist, make, monkeypatch
) -> None:
    done = []

    def work(ctx: kit.Context, given: Nothing) -> kit.Answer:
        done.append(1)
        return kit.Answer(headline="Done", sources=[source(OPEN)])

    make(work, "test.mine", private=True)
    make(work, "test.write", writes=True)
    specialist(asks=("test.write",))
    lead = all_profiles()[LEAD].model_copy(update={"private": False, "asks": ("test.write",)})
    monkeypatch.setitem(all_profiles(), LEAD, lead)

    run, _ = deep(
        db, founder, "Do it", move(ask("Do it")), move(use("test.mine"), use("test.write"), ask()),
        move(answer="Not possible."), move(answer="Not possible."),
    )  # fmt: skip

    assert not done and run["status"] == "done"
    errors = [s["response"]["told"].get("error", "") for s in run["steps"] if ":h:" in s["key"]
              and s["kind"] == "tool"]  # fmt: skip
    assert len(errors) == 3 and all(errors)


def test_what_may_not_leave_stays_hidden_through_a_helper(db, founder, specialist, make) -> None:
    def hidden(ctx: kit.Context, given: Nothing) -> kit.Answer:
        return kit.Answer(
            headline=f"Close {SECRET}", facts=[kit.Fact(label="Close", value=SECRET)],
            sources=[source()],
        )  # fmt: skip

    make(hidden)
    run, claude = deep(
        db, founder, "The close?", move(ask("The close?")), move(use("test.it")),
        move(answer="It is {{h1.r1.0}}."), move(answer="It is {{h1.r1.0}}."),
    )  # fmt: skip

    assert "98,765.4" in text(run)
    sent = str([(r.system, r.messages) for _, r in claude.seen])
    assert "98765" not in sent and "98,765" not in sent and "{{h1.r1.0}}" in sent


def test_a_helpers_words_are_no_proof(db, founder, specialist) -> None:
    run, _ = deep(
        db, founder, "The payment?", move(ask("Is a loan of 44,000 usual?")),
        move(answer="44,000 is what you said."), move(answer="It is ₹44,000."),
    )  # fmt: skip
    assert "44,000" not in text(run)


class Killed(BaseException):
    pass


@pytest.mark.parametrize("before", [True, False])
def test_killed_at_any_step_a_note_is_saved_once(
    db, founder, settings, specialist, monkeypatch, before
) -> None:
    """A run with a helper and a real change to memory, killed before and after every step."""
    from .test_gym_holds import decide

    note = {"text": "A loan of 20 years costs more interest than principal", "kind": "lesson"}
    script = [
        move(ask()), move(use("sums.loan", **LOAN)), move(answer="₹43,391.16 [h1.r1]."),
        move(use("memory.save", **note)), move(answer="₹43,391.16, and it is saved."),
    ]  # fmt: skip
    from finbuzz.core.db import Database

    app = Database(settings.app_url)
    app.open()

    def carry(run_id, claude) -> dict:
        run = go_on(db, founder, run_id, claude=claude)
        if run["status"] == "paused":
            decide(app, founder, run_id, yes=True)
            run = go_on(db, founder, run_id, claude=claude)
        return run

    whole = carry(gym.start(db, founder, {"task": LOAN_TASK, "effort": "deep"}), Fake(*script))
    assert whole["status"] == "done", whole["reason"]
    save, keys = Run._save, [s["key"] for s in whole["steps"]]

    for at in range(1, len(keys) + 1):
        with db.space(founder.tenant_id) as conn:
            conn.execute("DELETE FROM memories")
        run_id = gym.start(db, founder, {"task": LOAN_TASK, "effort": "deep"})
        claude, count = Fake(*script), []

        def dying(self, key, *args, at=at, count=count, **more):
            count.append(key)
            if before and len(count) == at:
                raise Killed
            row = save(self, key, *args, **more)
            if len(count) == at:
                raise Killed
            return row

        monkeypatch.setattr(Run, "_save", dying)
        with pytest.raises(Killed):
            carry(run_id, claude)
        monkeypatch.setattr(Run, "_save", save)
        lost_reply = before and count[-1].rsplit(":", 2)[-2:-1] == ["turn"]
        if lost_reply:  # The reply never reached the record, so this one call is made again.
            claude.script.insert(0, script[len(claude.seen) - 1])
        run = carry(run_id, claude)

        assert run["status"] == "done", (at, count[-1], run["reason"])
        assert [s["key"] for s in run["steps"]] == keys
        assert len(claude.seen) == len(script) + lost_reply
        with db.space(founder.tenant_id) as conn:
            assert conn.execute("SELECT count(*) AS n FROM memories").fetchone()["n"] == 1, at
    app.close()
