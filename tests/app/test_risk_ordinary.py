# ruff: noqa: F401, F811
"""The ordinary case from start to finish, and the same case with each single thing wrong.

A private investor in India, on the evening before: 10 INFY for delivery with a stop, one older
holding, prices of the end of the day. Said once before: limits, broker, posture of the day, a
complete journal. Written before: the idea with its entry and stop, and one rule.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from finbuzz.data.contracts import DataGap
from finbuzz.services.risk import breaker
from finbuzz.services.risk.steps import STEPS

from .service_help import decide, go_on, run_capability
from .test_risk_fresh import THU, TUE, data
from .test_risk_gate import covered, not_corrected, why
from .test_risk_words import WED, at

ORDER = {"symbol": "INFY", "entry": 1500, "quantity": 10, "stop": 1425,
         "rules": [{"rule": "calm", "answer": "followed"}]}  # fmt: skip


class World:
    """Everything through the same doors as the user. No typed rates: they are in the rule book."""

    def __init__(self, db, founder, at, settings) -> None:
        self.db, self.founder, self.at, self.settings = db, founder, at, settings
        self.data = data(WED)

    def do(self, name, **given) -> dict:
        run = run_capability(self.db, self.founder, name, given, data=self.data)
        if run["reason_code"] == "approval":  # Slips are made on purpose here.
            decide(self.settings, self.db, self.founder, run)
            run = go_on(self.db, self.founder, run["id"], data=self.data)
        assert run["result"]["payload"], run["reason"]
        return run["result"]["payload"]

    def prepare(self, skip=()) -> None:
        steps = {
            "limits": lambda: self.do("risk.set_limits", account=500000),
            "words": lambda: self.do(
                "risk.say_once", broker={"flat": 20, "depository": 15}, journal_complete=True,
                posture="NEW_ENTRY_ALLOWED"),
            "rule": lambda: self.do("risk.set_rule", rule_id="calm", text="I wait a day"),
            "holding": self.hold, "idea": self.plan,
        }  # fmt: skip
        for name, step in steps.items():
            if name not in skip:
                step()

    def hold(self, **deal) -> str:
        made = self.do("journal.new_idea", symbol="TCS", statement="Older", stop=1425)
        first = {"quantity": 10, "price": 1450, "day": "2026-02-16"} | deal
        self.do("journal.entry", idea=made["data"]["id"], deal=first)
        return made["data"]["id"]

    def plan(self, **new) -> str:
        idea = {"symbol": "INFY", "statement": "Steady", "planned_entry": 1500, "stop": 1425}
        return self.do("journal.new_idea", **(idea | new))["data"]["id"]

    def check(self, change=None, **given) -> dict:
        return self.do("risk.check_trade", orders=[ORDER | (change or {})], **given)


@pytest.fixture
def world(db, founder, at, settings) -> World:
    return World(db, founder, at, settings)


def test_the_ordinary_case_passes_with_only_the_order_typed(world) -> None:
    world.prepare()
    made = world.check()
    assert made["data"]["decision"] == "GO", why(made["data"])
    assert made["data"]["next"] == [] and made["headline"].startswith("No check speaks against it")
    [loss] = [t for t in made["tables"] if t["title"] == "Loss at the stop"]
    [[symbol, bare, full, planned]] = loss["rows"]
    assert (symbol, bare, planned) == ("INFY", 750, None) and 790 < full < 850
    assert "journal idea of 11 Mar" in " ".join(made["notes"])
    [words] = [t for t in made["tables"] if "not checked" in t["title"]]
    assert len(words["rows"]) == 3


# Each of these is the ordinary case with one thing changed.
WRONG = {
    # The order
    "no stop": (lambda w: None, {"stop": None}, "there is no stop"),
    "stop above": (lambda w: None, {"stop": 1575}, "wrong side"),
    "stop typo": (lambda w: None, {"stop": 142.5}, "written plan"),
    "no price": (lambda w: None, {"entry": None}, "missing"),
    "price typo": (lambda w: None, {"entry": 15000}, "from the last close"),
    "off the price step": (lambda w: None, {"entry": 1500.03}, "price step"),
    "no quantity": (lambda w: None, {"quantity": None}, "missing"),
    "half a share": (lambda w: None, {"quantity": 9.5}, "whole number"),
    "too many": (lambda w: None, {"quantity": 100}, "limit"),
    "short": (lambda w: None, {"short": True, "stop": 1575}, "sold short"),
    "unknown share": (lambda w: None, {"symbol": "INFYY"}, "no share called INFYY"),
    "rule not answered": (lambda w: None, {"rules": []}, "no answer to"),
    "rule broken": (
        lambda w: None, {"rules": [{"rule": "calm", "answer": "exception", "note": "x"}]},
        "exception to"),
    "less planned": (lambda w: None, {"planned_risk": 700}, "more than you planned"),
    # The clock
    "market is open": (lambda w: _clock(w, THU, 11), {}, "price now"),
    "next morning without a posture": (lambda w: _clock(w, THU, 8), {}, "posture is not known"),
    "a month later": (lambda w: _clock(w, date(2026, 4, 13), 20), {}, "outside your journal"),
    # The data
    "close not there yet": (lambda w: _data(w, data(TUE)), {}, "price now"),
    "market under the stop": (lambda w: _data(w, data(WED, infy=1400)), {}, "beyond your stop"),
    "holding fell": (lambda w: _data(w, data(WED, tcs=400)), {}, "loss limit broken"),
    "results soon": (
        lambda w: w.data.event("results", THU, "Results", "INFY"), {}, "Results on 12 Mar"),
    "no dates": (lambda w: _data(w, _no_events()), {}, "no event calendar"),
    "dates not covered": (
        lambda w: _data(w, covered(data(WED), notes=("Ends in 2025.",))), {}, "Ends in 2025"),
    "dates read long ago": (lambda w: _data(w, _dates_of(days=8)), {}, "dates is from 03 Mar"),
    "nobody knows when dates were read": (
        lambda w: _data(w, _dates_of(days=None)), {}, "when a list of company dates was last"),
    "no charges": (lambda w: _data(w, _no_rules()), {}, "charges"),
    "split not recorded": (lambda w: w.data.split("TCS", TUE, 2), {}, "split or bonus of TCS"),
    "holding not corrected for splits": (
        lambda w: _data(w, not_corrected(data(WED), "TCS")), {}, "TCS may miss a split"),
    "share not corrected for splits": (
        lambda w: _data(w, not_corrected(data(WED), "INFY")), {}, "close may miss a split"),
    # The journal
    "a holding without a price": (lambda w: _bare(w), {}, "SMALLCO"),
    "loss today": (lambda w: _lose(w), {}, "a loss in TCS"),
    "holding without a stop": (lambda w: _more(w, stop=None), {}, "no stop"),
    "holding with a stop typo": (lambda w: _more(w, stop=1425, typo=14250), {}, "beyond the price"),
    "sold option on the share": (lambda w: _option(w), {}, "sold option"),
    "kill switch": (
        lambda w: w.do("risk.stop_orders", reason="Strange fills"), {}, "Strange fills"),
    "posture turned": (
        lambda w: w.do("risk.say_once", posture="CASH_PRIORITY"), {}, "CASH_PRIORITY"),
    "word taken back": (
        lambda w: w.do("risk.say_once", journal_complete=False), {}, "outside your journal"),
}  # fmt: skip


def _clock(w, day, hour) -> None:
    w.at(day, hour)
    w.data = data(WED if day <= THU else day)


def _data(w, fake) -> None:
    w.data = fake


def _no_events():
    fake = data(WED)
    fake.events = lambda *a, **m: (_ for _ in ()).throw(DataGap("no_events", "nobody knows"))
    return fake


def _dates_of(days):
    """All days are covered, but by a list that was read this many days ago, or with no entry."""
    fake = data(WED)
    held = [] if days is None else fake._events
    old = datetime(2026, 3, 11, 12, tzinfo=UTC) - timedelta(days or 0)
    fake._events = [
        (m, e.model_copy(update={"source": e.source.model_copy(update={"retrieved_at": old})}))
        for m, e in held
    ]
    return fake


def _no_rules():
    fake, real = data(WED), data(WED).rule

    def rule(name, on=None):
        if name.startswith("stt."):
            raise DataGap("no_rule", f"the rule book has no rule {name}")
        return real(name, on)

    fake.rule = rule
    return fake


def _bare(w) -> None:
    made = w.do("journal.new_idea", symbol="SMALLCO", statement="x", stop=90)
    deal = {"quantity": 10, "price": 100, "day": "2026-02-16"}
    w.do("journal.entry", idea=made["data"]["id"], deal=deal)


def _lose(w) -> None:
    [row] = w.do("journal.ideas", symbol="TCS")["data"]["ideas"]
    deal = {"quantity": 1, "price": 1440, "day": str(WED)}
    w.do("journal.exit", idea=row["id"], deal=deal)


def _more(w, stop, typo=None) -> None:
    """INFY is held already, and its stop says nothing."""
    made = w.do("journal.new_idea", symbol="INFY", statement="Older too", stop=stop)
    w.do("journal.entry", idea=made["data"]["id"],
         deal={"quantity": 1, "price": 1450, "day": "2026-02-16"})  # fmt: skip
    if typo:
        w.do("journal.change_plan", idea=made["data"]["id"], stop=typo)


def _option(w) -> None:
    w.data.share("INFY26MAR1500CE", start=date(2026, 1, 1), closes=[40] * 50)
    made = w.do("journal.new_idea", symbol="INFY26MAR1500CE", statement="x", short=True, stop=60)
    w.do("journal.entry", idea=made["data"]["id"],
         deal={"quantity": 100, "price": 40, "day": str(WED)})  # fmt: skip


@pytest.mark.parametrize("name", WRONG)
def test_one_thing_wrong_is_never_a_go(world, name) -> None:
    world.prepare()
    spoil, change, says = WRONG[name]
    spoil(world)
    made = world.check(change)["data"]
    assert made["decision"] in ("REVIEW_REQUIRED", "NO_GO")
    assert says in why(made), why(made)
    # Everything that is wrong has a step, in the order of the list, with one plain sentence.
    steps = made["next"]
    found = {f["fix"] for o in made["orders"] for f in o["findings"]}
    assert [s["fix"] for s in steps] == [k for k in STEPS if k in found]
    assert all(s["do"] and s["because"] for s in steps)


@pytest.mark.parametrize(
    ("skipped", "says"),
    [("words", "brokerage"), ("idea", "not in a written plan"), ("holding", "no trades")],
)
def test_one_thing_never_done_is_never_a_go(world, skipped, says) -> None:
    world.prepare(skip=(skipped,))
    made = world.check()["data"]
    assert made["decision"] != "GO" and says in why(made), why(made)


def test_without_limits_there_is_no_answer(world) -> None:
    world.prepare(skip=("limits",))
    given = {"orders": [ORDER]}
    run = run_capability(world.db, world.founder, "risk.check_trade", given, data=world.data)
    assert run["result"]["payload"] is None and "save your risk limits first" in run["reason"]


# The written plan


@pytest.mark.parametrize(
    ("idea", "decision"),
    [
        ({"planned_entry": 1490}, "GO"),  # within 1%
        ({"planned_entry": 1450}, "NO_GO"),
        ({"stop": 1430}, "NO_GO"),  # the order gives more room than the plan
        ({"stop": 1420}, "GO"),
        ({"stop": None}, "NO_GO"),
        ({"planned_entry": None}, "NO_GO"),
        ({"short": True, "stop": 1600}, "NO_GO"),
    ],
)
def test_the_order_must_fit_the_plan(world, idea, decision) -> None:
    world.prepare(skip=("idea",))
    held = world.plan(**idea)
    for more in ({}, {"idea": held}):
        made = world.check(more)["data"]
        assert made["decision"] == decision, why(made)
    assert decision == "GO" or "written plan" in why(made)


# What you planned to lose


@pytest.mark.parametrize(
    ("planned", "decision"), [(None, "GO"), (750, "GO"), (900, "GO"), (749.99, "NO_GO")]
)
def test_a_planned_loss_is_compared_without_charges(world, planned, decision) -> None:
    world.prepare()
    made = world.check({"planned_risk": planned})
    assert made["data"]["decision"] == decision, why(made["data"])
    assert made["data"]["orders"][0]["loss"] == 750
    assert made["data"]["orders"][0]["loss_with_charges"] > 780


# What to do next


def test_the_steps_begin_with_what_is_quick_and_end_with_waiting(world) -> None:
    world.prepare(skip=("words", "idea"))
    _lose(world)
    world.data.event("results", THU, "Results", "INFY")
    made = world.check({"stop": None, "rules": []})
    fixes = [s["fix"] for s in made["data"]["next"]]
    assert fixes[0] == "order" and fixes[-1] == "calm"
    assert {"plan", "broker", "journal", "posture", "rules", "events"} <= set(fixes)
    assert made["tables"][0]["title"] == "What to do next"
    assert [r[0] for r in made["tables"][0]["rows"]] == list(range(1, len(fixes) + 1))


def test_every_reason_leads_to_a_step(world) -> None:
    """The code names its steps by key, so a missing one would only show up in use."""
    import re
    from pathlib import Path

    folder = Path(breaker.__file__).parent
    keys = set()
    for name in ("breaker", "checks", "elsewhere", "gate", "room", "shares", "totals"):
        text = (folder / f"{name}.py").read_text()
        keys |= set(re.findall(r'fix="(\w+)"', text))
    assert keys == set(STEPS)


def test_in_the_market_hours_typed_prices_are_enough(world) -> None:
    world.prepare()
    _clock(world, THU, 11)
    world.do("risk.say_once", posture="NEW_ENTRY_ALLOWED")
    made = world.check()["data"]
    [step] = made["next"]
    assert step["fix"] == "price" and "INFY, TCS" in step["do"]
    typed = [{"symbol": "INFY", "price": 1498}, {"symbol": "TCS", "price": 1502}]
    made = world.check(prices_now=typed)["data"]
    assert made["decision"] == "GO", why(made)


def test_the_next_morning_only_the_posture_is_asked_again(world) -> None:
    world.prepare()
    _clock(world, THU, 8)
    assert [s["fix"] for s in world.check()["data"]["next"]] == ["posture"]
    world.do("risk.say_once", posture="NEW_ENTRY_ALLOWED")
    assert world.check()["data"]["decision"] == "GO"
