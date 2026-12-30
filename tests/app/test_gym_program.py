"""On trial: one program that uses many services. It has the rights of its agent and no more."""

from __future__ import annotations

import pytest

from finbuzz.gym import work
from finbuzz.gym.run import start
from finbuzz.harness import runs
from finbuzz.harness.engine import advance
from finbuzz.services import kit
from finbuzz.services.registry import all_capabilities

from .fake_data import FakeData
from .fakes import Fake
from .gym_help import call
from .test_base_holds import SECRET, Nothing, source

RATES = """
got = use_all([("sums.loan", {"amount": 5000000, "yearly_rate": r, "months": 240}) for r in (8, 9)])
for r, g in zip((8, 9), got): print(r, g["Monthly payment"])
"""


def go(db, user, code: str, end: str = "Done."):
    groq, held = Fake(call(("program", {"code": code})), end), []

    def carry(run):
        order = work.Order("Compare 8% and 9%", "master-orchestrator", engine="groq", programs=True)
        held.append(work.carry(run, FakeData(), order))
        run.update(result=None)

    run_id = start(db, user, {"task": "Compare 8% and 9%"})
    advance(db, user.tenant_id, run_id, {"groq": groq}, carry, sleep=lambda _: None)
    run = runs.read(db, user, run_id)
    assert run["status"] == "done", run["reason"]
    [told] = [s["response"]["told"] for s in run["steps"] if s["name"] == "program"]
    return told, held[0], groq


@pytest.fixture
def make(monkeypatch):
    def add(run, name="test.it", **more) -> None:
        about = {"service": "Data & Rulebook", "title": "It", "does": "Does it", **more}
        made = kit.Capability(id=name, takes=Nothing, run=run, **about)
        monkeypatch.setitem(all_capabilities(), name, made)

    return add


def test_one_program_uses_a_service_many_times(db, founder) -> None:
    told, done, _ = go(db, founder, RATES, "₹41,822.00 at 8% and ₹44,986.30 at 9%.")
    assert told == {"printed": "8 41822.0\n9 44986.3\n", "uses": 2}
    assert work.answer(done).data["removed"] == 0
    assert [r["uses"] for r in done.desk.results.values()] == ["sums.loan"] * 2


@pytest.mark.parametrize("name", ["memory.delete", "risk.allow_orders", "gym.task", "no.such"])
def test_a_program_cannot_reach_more_than_its_agent(db, founder, name) -> None:
    code = f"try: use({name!r}, x=1)\nexcept RuntimeError as e: print('refused', e)"
    assert go(db, founder, code)[0]["printed"].startswith("refused")


def test_a_program_changes_nothing_and_sees_nothing_closed(db, founder, make) -> None:
    done = []

    def hidden(ctx: kit.Context, given: Nothing) -> kit.Answer:
        done.append(1)
        return kit.Answer(
            headline="x", facts=[kit.Fact(label="Close", value=SECRET)], sources=[source()]
        )

    make(hidden)
    code = "try: print(use('test.it'))\nexcept RuntimeError as e: print('refused', e)"
    told, _, groq = go(db, founder, code)
    assert "refused" in told["printed"] and done
    assert "98765" not in str([r.messages for _, r in groq.seen])

    make(hidden, "test.write", writes=True)
    done.clear()
    assert "refused" in go(db, founder, code.replace("test.it", "test.write"))[0]["printed"]
    assert not done


@pytest.mark.parametrize(
    "code",
    [
        "import socket; socket.create_connection(('1.1.1.1', 53), 2)",
        "print(open('/Users/' + __import__('getpass').getuser() + '/.zshrc').read())",
        "import subprocess; subprocess.run(['/bin/ls'], check=True)",
        "for n in range(99): use('sums.loan', amount=1000 + n, yearly_rate=8, months=12)",
        "1/0",
    ],
)
def test_a_program_that_misbehaves_ends_with_an_error(db, founder, code) -> None:
    told, _, _ = go(db, founder, code)
    assert "error" in told and "printed" not in told


def test_a_broken_program_is_told_why_and_nothing_about_this_mac(db, founder) -> None:
    told, _, _ = go(db, founder, "print(float(None))")
    assert "TypeError" in told["error"]
    assert "/" not in told["error"] and "finbuzz-box" not in told["error"]
