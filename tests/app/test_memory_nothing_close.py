"""When no note answers a question, the search says so and does not pass off the nearest ones."""

from __future__ import annotations

import pytest

from finbuzz.memory import Space, remember
from finbuzz.memory import search as finder

from .fakes import Fake
from .memory_help import home, use  # noqa: F401
from .test_ask import go
from .test_memory_in_questions import client_page  # noqa: F401
from .test_memory_services import do  # noqa: F401

pytestmark = pytest.mark.usefixtures("home")
NEAREST = "Nothing close was found. These are the nearest."
# One word of two in common: 0.35 for the stand-in, more than the floor and less than close.
FAR = "cement harbour"


@pytest.fixture
def me(db, founder) -> Space:
    space = Space(db, founder.tenant_id)
    remember(space, "user", "Never put money in cement makers", origin="you")
    return space


def test_the_nearest_notes_are_named_as_only_that(me) -> None:
    far = finder.recall(me, FAR)
    assert far.found and not far.close
    assert finder.recall(me, "money in cement makers").close


def test_nothing_at_all_is_not_close_either(me) -> None:
    held = finder.recall(me, "Quantum telescopes")
    assert not held.found and not held.close


def test_without_the_model_shared_words_decide(me, monkeypatch) -> None:
    use(monkeypatch, None)
    assert finder.recall(me, "money in cement makers").close
    assert not finder.recall(me, "Never buy harbour cranes, money advice").close


def test_the_page_says_it_first(do, me) -> None:  # noqa: F811
    said = do("search", question=FAR)["result"]["payload"]
    assert said["headline"] == NEAREST and said["tables"]
    assert do("search", question="cement makers")["result"]["payload"]["headline"] == "1 found."


def test_an_answer_says_that_its_notes_were_only_the_nearest(
    db, founder, me, client_page  # noqa: F811
) -> None:  # fmt: skip
    run = go(db, founder, FAR, Fake("I do not know."), Fake("no"))
    assert run["result"]["payload"]["notes_used"]
    assert "Nothing close to this question was found in your notes" in client_page(run["id"])
    run = go(db, founder, "money in cement makers", Fake("None."), Fake("no"))
    assert "Nothing close" not in client_page(run["id"])
