"""A question about an earlier day sees only what was known on that day, by every way there is."""

from __future__ import annotations

import json
import re
from datetime import date

import pytest

from finbuzz.memory import Entity, Link, Space, correct, graph, recall, remember, upkeep

from .memory_help import home  # noqa: F401
from .test_memory_services import do  # noqa: F401

pytestmark = pytest.mark.usefixtures("home")
APRIL = date(2022, 4, 1)


@pytest.fixture
def me(db, founder) -> Space:
    return Space(db, founder.tenant_id)


def test_a_pair_never_shows_a_later_wording(do, me) -> None:  # noqa: F811
    remember(me, "semantic", "Kite Ltd debt is 100 crore", origin="you",
             published_on=date(2022, 1, 1))  # fmt: skip
    b = remember(me, "semantic", "Kite Ltd debt is 200 crore", origin="you",
                 published_on=date(2022, 1, 2))  # fmt: skip
    upkeep.tidy(me)
    asked = {"question": "Kite Ltd debt", "known_on": "2022-04-01"}
    assert "200 crore" in str(do("search", **asked)["result"]["payload"]["tables"][1])
    correct(me, b.id, text="Kite Ltd debt is 777 crore", why="restated")
    assert upkeep.pairs(me) == []
    upkeep.tidy(me)
    past, now = do("search", **asked), do("search", question="Kite Ltd debt")
    # As a word of its own: the random id of a note may hold these digits too.
    assert not re.search(r"\b777\b", json.dumps(past["result"]["payload"]))
    assert re.search(r"\b777\b", json.dumps(now["result"]["payload"]["tables"][1]))


def test_a_pair_you_settled_comes_back_when_one_note_says_something_new(me) -> None:
    a = remember(me, "semantic", "Kite Ltd debt is 100 crore", origin="you")
    b = remember(me, "semantic", "Kite Ltd debt is 200 crore", origin="you")
    upkeep.tidy(me)
    upkeep.both_right(me, a.id, b.id)
    correct(me, b.id, text="Kite Ltd debt is 300 crore", why="new")
    assert upkeep.tidy(me).pairs == 1


def test_each_end_of_a_link_is_seen_from_the_day_it_was_known(me) -> None:
    ravi, vayu = Entity("person", "Ravi K"), Entity("company", "Vayu Power")
    note = remember(me, "temporal", "Ravi chairs it", origin="you", published_on=date(2022, 1, 1),
                    links=[Link(ravi, "chairs", vayu)])  # fmt: skip
    first, second = date(2022, 2, 1), date(2022, 3, 1)
    correct(me, note.id, true_to=first, why="ended", published_on=date(2022, 2, 2))
    correct(me, note.id, true_to=second, why="it was March", published_on=date(2022, 6, 1))

    def until(day: date | None) -> list:
        return [x["true_to"] for x in graph.around(me, "Ravi K", known_on=day)["links"]]

    assert until(date(2022, 1, 15)) == [None]
    assert until(APRIL) == [first]
    assert until(None) == [second]


def test_a_name_added_today_does_not_find_the_wording_of_that_time(me) -> None:
    orchid = Entity("company", "Orchid Ltd")
    remember(me, "semantic", "A shop", origin="you", about=[orchid], published_on=APRIL)
    note = remember(me, "semantic", "The auditor left early", origin="you", published_on=APRIL)
    correct(me, note.id, text="The auditor of Orchid Ltd left early", why="name")
    upkeep.tidy(me)
    asked = {"ways": ("links",), "known_on": date(2022, 5, 1)}
    assert [f.text for f in recall(me, "Orchid Ltd", **asked).found] == ["A shop"]
    assert len(recall(me, "Orchid Ltd", ways=("links",)).found) == 2


def test_a_name_learned_later_still_finds_an_old_text_that_held_it(me) -> None:
    remember(me, "semantic", "Orchid Ltd opened a shop", origin="you", published_on=APRIL)
    remember(me, "semantic", "New", origin="you", about=[Entity("company", "Orchid Ltd")])
    upkeep.tidy(me)
    found = recall(me, "Orchid Ltd", ways=("links",), known_on=date(2022, 5, 1)).found
    assert [f.text for f in found] == ["Orchid Ltd opened a shop"]
