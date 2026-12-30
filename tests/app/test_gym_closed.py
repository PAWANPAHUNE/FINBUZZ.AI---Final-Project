"""A figure that no model may see: whatever the model writes, it learns nothing of it."""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest

from finbuzz.gym import results, work
from finbuzz.gym.run import start
from finbuzz.harness import runs
from finbuzz.harness.engine import advance
from finbuzz.services import kit
from finbuzz.services.registry import all_capabilities

from .fake_data import LOCAL_ONLY, FakeData
from .fakes import Fake
from .gym_help import call, held, move, play, use
from .test_base_holds import Nothing

LAST = 1537.35
PRICE = use("data.prices", symbol="INFY")
ROLE = "financial-news"
SPELLINGS = [
    "{{r1.0}}", "{{\nr1.0}}", "{{\tr1.0 }}", "{{\u00a0r1.0}}", " {{ r1.0\r\n}}", "{{\u2003r1.0}}",
]  # fmt: skip


def barred() -> FakeData:
    """One share whose prices no hosted model may read."""
    data, first = FakeData(rights=LOCAL_ONLY), date.today() - timedelta(60)
    data.share("INFY", start=first, closes=[1500.0] * 29 + [LAST])
    return data


def go(db, user, engine: str, *turns, **more) -> tuple[dict, str]:
    say = move if engine == "claude" else call
    end = [move(answer="Done.") if engine == "claude" else "Done."] * 3
    model = Fake(*(say(*t) for t in turns), *end)
    more = {"agent": ROLE, "data": barred(), **more}
    run = play(db, user, "Look at INFY", engine=engine, **{engine: model}, **more)
    return run, json.dumps([r.model_dump(exclude={"tools", "answer"}) for _, r in model.seen],
                           default=str, ensure_ascii=False)  # fmt: skip


def told(run: dict, name: str = "") -> list[dict]:
    steps = [s for s in run["steps"] if s["kind"] == "tool" and name in ("", s["name"])]
    return [s["response"]["told"] for s in steps if "told" in s["response"]]


def leaks(sent: str) -> bool:
    return "1537" in sent or "1,537" in sent


@pytest.mark.parametrize("engine", ["groq", "claude"])
@pytest.mark.parametrize("slot", SPELLINGS)
def test_a_slot_is_closed_however_it_is_written(db, founder, engine, slot) -> None:
    run, sent = go(
        db, founder, engine, [PRICE], [use("sums.loan", amount=slot, yearly_rate=0, months=1)],
        [("calculate", {"expression": f"{slot} * 1"})],
    )  # fmt: skip

    assert run["status"] == "done", run["reason"]
    assert not leaks(sent)
    assert LAST in [f["value"] for p in held(run)["parts"] for f in p["facts"]], "you see it"


def test_filling_names_every_slot_it_filled_also_deep_inside_and_in_a_key() -> None:
    given = {"a": ["{{\nr1.0}}", {"{{r2.1}}": "x {{ r3a.2 }} y"}], "b": 5}
    filled, used = results.fill(given, lambda ref, n: f"<{ref}/{n}>")
    assert filled == {"a": ["<r1/0>", {"<r2/1>": "x <r3a/2> y"}], "b": 5}
    assert used == [("r1", 0), ("r2", 1), ("r3a", 2)]


def test_no_result_of_a_closed_slot_is_open_even_if_a_source_says_so(db, founder, monkeypatch):
    """The flag of the result decides too, and not only the rights that came along."""
    real = kit.Context.take_over
    monkeypatch.setattr(kit.Context, "take_over", lambda self, sources, limits: None)
    run, sent = go(
        db, founder, "groq", [PRICE], [use("sums.loan", amount="{{r1.0}}", yearly_rate=0, months=1)]
    )  # fmt: skip
    monkeypatch.setattr(kit.Context, "take_over", real)
    assert run["status"] == "done" and not leaks(sent)


def test_a_helper_neither_gets_nor_brings_a_closed_figure(db, founder) -> None:
    ask = ("helper", {"agent": "swing-trading", "task": "Look at INFY, and at {{r1.0}}"})
    run, sent = go(
        db, founder, "claude", [PRICE], [ask], [PRICE],
        [use("sums.loan", amount="{{\nh1.r1.0}}", yearly_rate=0, months=1),
         use("sums.loan", amount="{{\nr1.0}}", yearly_rate=0, months=1)],
        agent="master-orchestrator", effort="deep",
    )  # fmt: skip
    assert run["status"] == "done", run["reason"]
    assert told(run, "helper") and not leaks(sent)


# Bit by bit


@pytest.mark.parametrize(
    "sum_",
    ["sqrt({{r1.0}} - %d)", "ln({{r1.0}} - %d)", "1 / floor({{r1.0}} / %d)",
     "10 ** ({{r1.0}} - %d)", "({{r1.0}} < %d) + 1"],
)  # fmt: skip
def test_a_sum_with_a_closed_slot_always_answers_the_same(db, founder, sum_) -> None:
    probes = [("calculate", {"expression": sum_ % n}) for n in (1000, 2000)]
    run, sent = go(db, founder, "groq", [PRICE], probes)
    one, other = [{k: v for k, v in t.items() if k != "ref"} for t in told(run, "calculate")]
    assert json.dumps(one).replace("r2.", "r2a.") == json.dumps(other).replace("r2b.", "r2a.")
    assert not leaks(sent) and "error" not in one


def test_you_read_why_a_closed_sum_failed(db, founder) -> None:
    run, sent = go(db, founder, "groq", [PRICE], [("calculate", {"expression": "{{r1.0}} / 0"})])
    assert any("division by zero" in n for n in run["result"]["payload"]["notes"])
    assert "division by zero" not in sent


@pytest.fixture
def above(monkeypatch):
    def run(ctx: kit.Context, given) -> kit.Answer:
        if given.x < given.limit:
            raise kit.CannotDo("below")
        return kit.Answer(headline="Above", facts=[kit.Fact(label="It", value=1)])

    class Two(Nothing):
        limit: float = 0

    about = {"service": "Data & Rulebook", "title": "It", "does": "Does it"}
    made = kit.Capability(id="test.above", takes=Two, run=run, **about)
    monkeypatch.setitem(all_capabilities(), "test.above", made)


def test_services_cannot_be_asked_again_and_again_about_a_closed_figure(db, founder, above):
    """One refusal is told. After it, a yes and a no look the same for the rest of the task."""

    def ask(limit: int):
        return use("test.above", x="{{r1.0}}", limit=limit)

    run, _ = go(
        db, founder, "groq", [PRICE], [ask(2000)], [ask(1000), ask(1800)],
        [("open", {"name": "r3"}), ("open", {"name": "r3b"}),
         ("calculate", {"expression": "{{r3.0}}+1"}), ("calculate", {"expression": "{{r3b.0}}+1"})],
        agent="master-orchestrator",
    )  # fmt: skip
    tries = told(run, "use")[1:]
    assert "error" in tries[0]
    assert tries[1] == tries[2] and "ref" not in tries[1]
    opened = [json.dumps(t).replace("r3b", "r3") for t in told(run, "open")]
    summed = [json.dumps(t).replace("r3b", "r3") for t in told(run, "calculate")]
    assert opened[0] == opened[1] and summed[0] == summed[1]
    assert [p["headline"] for p in held(run)["parts"]].count("Above") == 1, "you see the one yes"


def test_a_program_learns_nothing_from_a_closed_service(db, founder, above) -> None:
    code = (
        "for n in (1000, 2000):\n"
        "    try: use('test.above', x='{{\\nr1.0}}', limit=n); print('yes')\n"
        "    except RuntimeError as e: print(e)"
    )
    groq = Fake(call(PRICE), call(("program", {"code": code})), "Done.")
    made = []

    def carry(run):
        order = work.Order("Look at INFY", "master-orchestrator", engine="groq", programs=True)
        made.append(work.carry(run, barred(), order))
        run.update(result=None)

    run_id = start(db, founder, {"task": "Look at INFY"})
    advance(db, founder.tenant_id, run_id, {"groq": groq}, carry, sleep=lambda _: None)
    run = runs.read(db, founder, run_id)
    assert run["status"] == "done", run["reason"]
    [out] = told(run, "program")
    one, other = out["printed"].strip().split("\n")
    assert one == other != "yes"


def test_an_agent_is_shown_no_data_words_and_no_table_of_headlines() -> None:
    headlines = kit.Table(title="News", columns=["What"], rows=[["Vayu wins"]], told=True)
    found = kit.Answer(
        headline="Read.", facts=[kit.Fact(label="Grade", value=3, how="Weak, from closed data")],
        tables=[headlines],
    )  # fmt: skip
    closed = json.dumps(results.for_model("r1", "A check", found, open_=False))
    assert "Weak" not in closed
    opened = json.dumps(results.for_model("r1", "A check", found, open_=True))
    saved = {"ref": "r1", "open": True, "answer": found.model_dump(mode="json")}
    assert "Vayu" not in opened and "Vayu" not in json.dumps(results.page_of(saved, 1))
