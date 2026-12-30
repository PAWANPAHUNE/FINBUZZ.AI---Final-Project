"""Only notes that say the same are joined, and deleting one never takes another with it."""

from __future__ import annotations

import pytest

from finbuzz.memory import Space, correct, delete, recall, remember, upkeep
from finbuzz.memory.records import same_words
from finbuzz.memory.store import versions

from .memory_help import home  # noqa: F401

pytestmark = pytest.mark.usefixtures("home")
DIFFERENT = [
    ("Buy when RSI < 30", "Buy when RSI > 30"),
    ("The change was -5% that day", "The change was 5% that day"),
    ("मेरे पिता के लिए पैसा रखो", "मेरे पोता के लिए पैसा रखो"),
    ("काम करो", "कम करो"),
    ("Stop at 100", "Stop at ~100"),
    ("Margin is 5M", "Margin is 5m"),
    ("A debt of the firm", "The debt of a firm"),
]


@pytest.fixture
def me(db, founder) -> Space:
    return Space(db, founder.tenant_id)


@pytest.mark.parametrize(("one", "other"), DIFFERENT)
def test_what_says_something_else_stays_two_notes_and_both_are_found(me, one, other) -> None:
    assert same_words(one) != same_words(other)
    a = remember(me, "semantic", one, origin="you", title="Rule")
    b = remember(me, "semantic", other, origin="you", title="Rule")
    assert upkeep.tidy(me).merged == 0
    assert {f.id for f in recall(me, f"Rule {one}").found} == {a.id, b.id}
    delete(me, [a.id])
    assert versions(me, b.id)


@pytest.mark.parametrize("n", [0, 1])
def test_opposite_rules_are_shown_as_a_pair(me, n) -> None:
    for text in DIFFERENT[n]:
        remember(me, "semantic", text, origin="you")
    upkeep.tidy(me)
    assert len(upkeep.pairs(me)) == 1


def test_a_hindi_no_is_seen(me) -> None:
    remember(me, "semantic", "वायु पावर सुरक्षित है", origin="you")
    remember(me, "semantic", "वायु पावर सुरक्षित नहीं है", origin="you")
    upkeep.tidy(me)
    assert [p["why"] for p in upkeep.pairs(me)] == [upkeep.OPPOSITE]


def test_the_same_text_under_another_name_or_question_is_not_a_repeat(me) -> None:
    remember(me, "semantic", "Debt is too high", origin="you", title="Infosys")
    remember(me, "semantic", "Debt is too high", origin="you", title="TCS")
    remember(me, "semantic", "Debt is too high", origin="you", title="TCS", cue="What of ITC?")
    assert upkeep.tidy(me).merged == 0


def test_deleting_a_note_keeps_a_repeat_that_it_no_longer_repeats(me) -> None:
    kept = remember(me, "semantic", "The fee is 1%", origin="you")
    repeat = remember(me, "semantic", "The  fee is 1%.", origin="you")
    assert upkeep.tidy(me).merged == 1
    gone = delete(me, [kept.id])
    assert set(gone.notes) == {kept.id, repeat.id}

    kept = remember(me, "semantic", "The tax is 1%", origin="you")
    repeat = remember(me, "semantic", "The tax is 1%.", origin="you")
    upkeep.tidy(me)
    # Joined by hand in an earlier time: it says something else than any version of the kept one.
    with me.db.space(me.tenant_id) as conn:
        other = remember(me, "semantic", "The tax is not 1%", origin="you")
        conn.execute("UPDATE memories SET merged_into = %s WHERE id = %s", (kept.id, other.id))
    correct(me, kept.id, text="The tax is 2%", why="new law")
    delete(me, [kept.id])
    assert versions(me, repeat.id) == [] and versions(me, other.id)[0]["merged_into"] is None


def templates(me, few: int) -> None:
    for n in range(few):
        remember(me, "semantic", f"Vayu Power sold {n + 3} turbines", origin="you", fill=False)


def test_many_pairs_of_one_kind_do_not_hide_another_kind(me, monkeypatch) -> None:
    monkeypatch.setattr(upkeep, "MOST_PAIRS", 5)
    templates(me, 6)
    a = remember(me, "semantic", "Kaveri Bank lends mainly against gold jewellery", origin="you")
    b = remember(me, "semantic", "Mainly against gold jewellery Kaveri Bank lends", origin="you")
    done = upkeep.tidy(me)
    held = {frozenset((p["first_id"], p["second_id"])): p["why"] for p in upkeep.pairs(me)}
    assert held[frozenset((a.id, b.id))] == upkeep.REPEAT and len(held) == 6
    assert done.more


def test_a_pair_you_settled_takes_no_room_from_a_new_one(me, monkeypatch) -> None:
    monkeypatch.setattr(upkeep, "MOST_PAIRS", 3)
    templates(me, 3)
    assert not upkeep.tidy(me).more
    for pair in upkeep.pairs(me):
        upkeep.both_right(me, pair["first_id"], pair["second_id"])
    new = remember(me, "semantic", "Vayu Power sold 90 turbines", origin="you")
    done = upkeep.tidy(me)
    assert done.pairs == 3 and not done.more
    assert all(new.id in (p["first_id"], p["second_id"]) for p in upkeep.pairs(me))


ONE_FACT = [
    ("Infosys guided for 3 to 5 percent revenue growth in FY2027.",
     "Infosys expects 1 to 2 percent revenue growth."),
    ("Infosys guided for 3 to 5 percent", "Infosys: 1 to 2 percent revenue growth guided"),
    ("Infosys revenue grew 3 percent in FY2025-26", "Infosys revenue growth was 2 percent in FY26"),
    ("The target of Vayu Power is 1,250 rupees", "Vayu Power has a target price of 1,150 rupees"),
]  # fmt: skip
NOT_ONE_FACT = [
    ("Infosys expects 3 percent revenue growth", "TCS expects 2 percent revenue growth"),
    ("Infosys grew its revenue by 3 percent in Q1 FY2027",
     "Infosys revenue growth was 2 percent in Q2 FY2027"),
    ("Infosys revenue grew 3 percent in FY2025-26", "Infosys revenue growth was 2 percent in FY27"),
    ("Infosys closed at 1,500 on 3 December 2026", "On 4 December 2026 Infosys closed at 1,520"),
    ("Infosys expects 3 percent revenue growth", "Infosys has 3,20,000 people"),
    ("Infosys expects 3 percent revenue growth", "Infosys had a profit margin of 21 percent"),
    ("Infosys revenue grew in March by 3 percent", "Infosys revenue grew 2 percent in April"),
    ("Infosys expects 3 percent revenue growth", "Infosys expects growth in revenue of 3 percent"),
]  # fmt: skip


@pytest.mark.parametrize("n", range(len(ONE_FACT)))
def test_two_figures_for_one_fact_are_a_pair_in_whatever_words(me, n) -> None:
    for text in ONE_FACT[n]:
        remember(me, "semantic", text, origin="you")
    assert upkeep.tidy(me).merged == 0
    assert [p["why"] for p in upkeep.pairs(me)] == [upkeep.ONE_FACT]


@pytest.mark.parametrize("n", range(len(NOT_ONE_FACT)))
def test_figures_of_another_name_time_or_thing_are_no_pair(me, n) -> None:
    for text in NOT_ONE_FACT[n]:
        remember(me, "semantic", text, origin="you")
    upkeep.tidy(me)
    assert upkeep.ONE_FACT not in [p["why"] for p in upkeep.pairs(me)]


def test_both_right_holds_at_the_first_press_after_a_correction(me) -> None:
    a = remember(me, "semantic", "My stop for swing trades is 5%", origin="you")
    b = remember(me, "semantic", "My stop for swing trades is 8%", origin="you")
    upkeep.tidy(me)
    correct(me, b.id, text="My stop for swing trades is 7%", why="typed it wrong")
    upkeep.both_right(me, a.id, b.id)
    upkeep.tidy(me)
    assert upkeep.pairs(me) == []
    correct(me, a.id, text="My stop for swing trades is 4%", why="changed my mind")
    upkeep.tidy(me)
    assert len(upkeep.pairs(me)) == 1
