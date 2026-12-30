"""Deleting, through the services and inside saved runs, where copies of a note collect."""

from __future__ import annotations

import pytest

from finbuzz.harness import feedback, runs
from finbuzz.harness.engine import Run
from finbuzz.memory import Space, capsule, correct, delete, evidence, recall, remember
from finbuzz.memory.capsule import Done, Limit, Moving, Proof
from finbuzz.memory.store import versions

from .fakes import Fake
from .memory_help import home, let_out  # noqa: F401
from .test_ask import go
from .test_memory_notes import everywhere, outside
from .test_memory_services import do, fact, table  # noqa: F401

pytestmark = pytest.mark.usefixtures("home", "let_out")
SECRET = "Zanzibar sells at a loss"


@pytest.fixture
def me(db, founder) -> Space:
    return Space(db, founder.tenant_id)


@pytest.fixture
def folder(tmp_path):
    made = tmp_path / "vault"
    made.mkdir()
    return made


def note_id(do, question: str = "Zanzibar loss") -> str:  # noqa: F811
    return table(do("search", question=question))[0][-2]


def test_a_note_taken_from_a_new_file_leaves_nothing(do, owner, folder, tmp_path) -> None:  # noqa: F811
    (folder / "Idea.md").write_text(SECRET)
    change = table(do("sync"))[0][4]
    do("decide", change=change, choice="use mine")
    do("delete", note=note_id(do, "sells at a loss"))
    assert everywhere(owner, tmp_path) == []


def test_after_keeping_both_the_new_note_can_be_deleted_whole(do, owner, folder, tmp_path) -> None:  # noqa: F811
    do("save", text="Vayu Power is a mill")
    do("sync")
    [file] = folder.glob("*.md")
    file.write_text(file.read_text().replace("Vayu Power is a mill\n\n%%", f"{SECRET}\n\n%%"))
    do("decide", change=table(do("sync"))[0][4], choice="keep both")
    do("delete", note=note_id(do, "sells at a loss"))
    assert everywhere(owner, tmp_path) == []
    assert table(do("search", question="Vayu Power"))[0][0] == "Vayu Power is a mill"


def test_an_edit_that_waits_goes_with_its_note(do, owner, folder, tmp_path) -> None:  # noqa: F811
    note = fact(do("save", text="Vayu Power is a mill"), "Note")
    do("sync")
    [file] = folder.glob("*.md")
    for said in (SECRET, "Zanzibar once more"):
        file.write_text(file.read_text().replace("\n\n%%", f"\n{said}\n\n%%"))
        do("sync")
    done = do("delete", note=note)["result"]["payload"]
    # The file holds your own words, so it stays, and the page names it.
    assert everywhere(owner, tmp_path) == [file.name] and file.name in " ".join(done["notes"])
    assert "what stays" in done["headline"] and "went too: 2" in " ".join(done["notes"])


def test_quoted_lines_go_and_a_pasted_copy_is_named(  # noqa: F811
    do,  # noqa: F811
    me,
    db,
    founder,
    owner,
    folder,
    tmp_path,  # noqa: F811
) -> None:
    text = "My rule for Vayu:\n- zanzibar goes first in line.\nThen zanzibar pays the rest."
    note = fact(do("save", text=text, kind="goal, limit or preference"), "Note")
    go(db, founder, "What is my rule for Vayu?", Fake("You said: zanzibar goes first in line."),
       Fake("no"))  # fmt: skip
    (folder / "Pasted.md").write_text(f"My page.\n{text}\nMore of mine.")
    assert fact(do("sync"), "Waiting for your choice") == 1
    done = do("delete", note=note)["result"]["payload"]
    assert everywhere(owner, tmp_path) == ["Pasted.md"]
    assert "Pasted.md" in " ".join(done["notes"])


def test_a_pair_listed_by_tidy_goes_too(do, owner, tmp_path) -> None:  # noqa: F811
    first = fact(do("save", text="Zanzibar owes ₹40 crore"), "Note")
    do("save", text="Other owes ₹40 crore")
    second = fact(do("save", text="Zanzibar owes ₹70 crore"), "Note")
    assert table(do("tidy"))
    do("delete", note=first)
    do("delete", note=second)
    assert everywhere(owner, tmp_path) == []


def test_a_removed_file_can_delete_its_note(do, folder) -> None:  # noqa: F811
    note = fact(do("save", text="Vayu Power is a mill"), "Note")
    do("sync")
    [file] = folder.glob("*.md")
    file.unlink()
    done = do("decide", change=table(do("sync"))[0][4], choice="use mine")
    assert done["status"] == "done", done["reason"]
    assert do("history", note=note)["reason"] == "There is no such note"


def test_a_diary_you_keep_out_of_finbuzz_is_not_copied(do, owner, folder, tmp_path) -> None:  # noqa: F811
    (folder / "Diary.md").write_text("zanzibar holiday")
    change = table(do("sync"))[0][4]
    do("decide", change=change, choice="keep Finbuzz's")
    assert fact(do("sync"), "Waiting for your choice") == 0
    assert "vault_changes" not in everywhere(owner, tmp_path / "exports")


def test_whoever_reads_a_note_in_a_run_loses_it_too(me, db, founder, owner, tmp_path) -> None:
    """A later part only calls `recall` or `evidence.search`, and saves what it got."""
    note = remember(me, "semantic", SECRET, origin="you")
    paper = evidence.add(
        me, evidence.Document(kind="news", title="Paper", source=outside()),
        [evidence.Chunk("Zanzibar closed its shop")],
    )  # fmt: skip
    run = Run(db, founder.tenant_id, runs.ask(db, founder, "Go"), {})
    found = [*recall(run, "sells at a loss").found, *evidence.search(run, "closed shop").found]
    assert len(found) == 2
    run.note("read", "tool", "read", {}, lambda: {"texts": [f.text for f in found]})
    limit = Limit(text=SECRET)
    capsule.start(run, "Go", limits=[limit])
    capsule.keep(run, evidence=[Proof(ref=found[0].ref, quote=SECRET, source="you")])
    capsule.compact(run, Moving(done=(Done(what=SECRET),)))
    delete(me, [note.id])
    evidence.remove(me, paper.id)
    # A limit you gave the run is not the note, even in the same words, and never gets weaker.
    assert everywhere(owner, tmp_path) == ["capsules"]
    page = capsule.latest(run)
    assert page.kept.limits == (limit,) and page.kept.evidence[0].quote == "[deleted note]"
    assert "Zanzibar" not in page.moving.done[0].what


def test_a_delete_does_not_hide_that_a_capsule_was_tampered_with(me, db, founder, owner) -> None:
    note = remember(me, "semantic", SECRET, origin="you")
    run = Run(db, founder.tenant_id, runs.ask(db, founder, "Go"), {})
    [found] = recall(run, "sells at a loss").found
    capsule.start(run, "Go", limits=[Limit(text="At most 20% in banks")])
    capsule.keep(run, evidence=[Proof(ref=found.ref, quote=SECRET, source="you")])
    owner.execute("UPDATE capsules SET kept = replace(kept, '20%', '90%')")
    delete(me, [note.id])
    with pytest.raises(capsule.CapsuleBroken):
        capsule.latest(run)


def test_a_wrong_answer_that_quoted_a_note_forgets_the_note(me, db, founder, owner) -> None:
    note = remember(me, "user", "Vayu Power dividend: my zanzibar rule", origin="you")
    go(db, founder, "What is the dividend of Vayu Power?",
       Fake("You said: Vayu Power dividend: my zanzibar rule"), Fake("no"))  # fmt: skip
    feedback.was_wrong(me, feedback.answered(me), "It paid ₹14.")
    delete(me, [note.id])
    [case] = feedback.cases(me)
    assert "zanzibar" not in case["wrong_answer"]


def test_a_correction_too_long_to_be_sent_along_is_refused(do, db, founder) -> None:  # noqa: F811
    go(db, founder, "What is the dividend of Vayu Power?", Fake("None."), Fake("no"))
    for text in ("It paid more. " * 200, "इसने लाभांश दिया। " * 60):
        run = do("feedback", was="wrong", right_answer=text)
        assert run["result"]["payload"] is None and "too long" in run["reason"]
    long = ("It paid ₹14 a share. " * 200)[: feedback.MOST_RIGHT * 3]
    do("feedback", was="wrong", right_answer=long)
    model = Fake("It paid ₹14.")
    go(db, founder, "What is the dividend of Vayu Power?", model, Fake("no"))
    assert "₹14" in str(model.seen[0][1].messages)


def test_a_model_cannot_wash_the_mark_outside_off_a_note(me) -> None:
    note = remember(me, "semantic", "Vayu is cheap", origin="outside", source=outside())
    assert correct(me, note.id, text="Vayu is very cheap", why="x", origin="model")
    assert versions(me, note.id)[0]["origin"] == "outside"
