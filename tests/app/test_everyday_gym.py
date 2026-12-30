"""The questions of everyday.yaml in the Gym: is the right service among those shown?"""

from __future__ import annotations

from finbuzz.agents.profiles import GENERAL, all_profiles
from finbuzz.gym.finder import Finder
from finbuzz.skills.library import Library

from .test_everyday import ASKED

MORE = [
    ("how much tax if i sell my shares today", "tax.if_i_sell"),
    ("I want to buy 100 shares of INFY for delivery. What will all charges be if I sell them after "
     "11 months at 10% more, and how much is left after tax?", "tax.if_i_sell"),
    ("what is left after tax and charges", "tax.if_i_sell"),
    ("from which day is my gain long term", "tax.if_i_sell"),
]  # fmt: skip


def test_the_service_that_answers_is_among_those_found(db, founder) -> None:
    finder = Finder(Library(db, founder.tenant_id))
    asked = [(a["ask"], a["by"]) for a in ASKED if a["by"] != "none"] + MORE
    lost = {}
    for ask, by in asked:
        rows = [r["name"] for r in finder.find(ask, all_profiles()[GENERAL])]
        print(rows.index(by) + 1 if by in rows else "-", by, "|", ask, "|", rows[:3])
        if by not in rows:
            lost[ask] = by
    assert not lost
