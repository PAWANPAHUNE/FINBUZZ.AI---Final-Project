"""Your own words in the Obsidian folder are never lost in silence."""

from __future__ import annotations

from pathlib import Path

import pytest

from finbuzz.memory import Refused, Space, correct, delete, remember, sync, upkeep, vault
from finbuzz.memory.store import versions

from .memory_help import home, let_out  # noqa: F401
from .test_memory_notes import outside
from .test_memory_services import do, fact  # noqa: F401
from .test_memory_vault import edit, only

pytestmark = pytest.mark.usefixtures("home", "let_out")
FIRST = "Vayu Power is a mill"


@pytest.fixture
def me(db, founder) -> Space:
    return Space(db, founder.tenant_id)


@pytest.fixture
def folder(home) -> Path:  # noqa: F811
    return home / "vault"


@pytest.fixture
def note(me, folder):
    made = remember(me, "semantic", FIRST, origin="you", title="Vayu")
    sync.sync(me)
    return made


def texts(me) -> list[str]:
    return [c["text"] for c in sync.waiting(me)]


def test_words_typed_at_the_end_of_a_file_are_proposed(me, note, folder) -> None:
    file = only(folder)
    file.write_text(file.read_text() + "\nMy thought at the end\n- [[Kavi Foods]]\n")
    sync.sync(me)
    correct(me, note.id, text="Changed in the app", why="x")
    sync.sync(me)
    assert "My thought at the end" in file.read_text()
    [change] = sync.waiting(me)
    assert change["text"] == f"{FIRST}\n\nMy thought at the end\n- [[Kavi Foods]]"
    sync.decide(me, change["id"], "use_mine")
    assert "My thought" in versions(me, note.id)[0]["text"]


def test_lines_added_at_the_top_are_carried_along(me, note, folder) -> None:
    file = only(folder)
    added = "tags:\n  - mill\n- odd\nmynote: keep this\n"
    edit(file, "---\n\n#", f"{added}---\n\n#")
    sync.sync(me)
    assert sync.waiting(me) == []
    for n in range(2):
        correct(me, note.id, text=f"Changed in the app {n}", why="x")
        sync.sync(me)
        assert added in file.read_text() and f"in the app {n}" in file.read_text()


def test_a_changed_line_of_finbuzz_at_the_top_is_reported(me, note, folder) -> None:
    file = only(folder)
    edit(file, 'status: "user_stated"', 'status: "checked"')
    assert "top" in sync.sync(me).skipped[file.name]


def test_an_edit_stays_when_the_note_becomes_private(me, note, folder) -> None:
    file = only(folder)
    edit(file, FIRST, "My long analysis")
    correct(me, note.id, text="I bought 500 INFY at 1400", why="x")
    report = sync.sync(me)
    assert "My long analysis" in file.read_text() and file.name in report.skipped
    [change] = sync.waiting(me)
    # Once you chose, nothing is kept from you and the private file goes.
    sync.decide(me, change["id"], "keep_finbuzz")
    assert not file.exists()


def test_lines_at_the_top_are_shown_when_a_private_file_goes(me, note, folder) -> None:
    file = only(folder)
    edit(file, "---\n\n#", "mynote: keep this\n---\n\n#")
    sync.sync(me)
    correct(me, note.id, text="I bought 500 INFY at 1400", why="x")
    report = sync.sync(me)
    assert not file.exists() and report.lines_gone == {file.name: ("mynote: keep this",)}


def test_each_wording_waits_as_its_own_row(me, note, folder) -> None:
    file = only(folder)
    edit(file, FIRST, "First draft")
    sync.sync(me)
    edit(file, "First draft", "Second draft")
    sync.sync(me)
    sync.sync(me)
    assert texts(me) == ["First draft", "Second draft"]
    file.unlink()
    sync.sync(me)
    assert texts(me) == ["First draft", "Second draft", ""]
    gone = sync.waiting(me)[2]
    for choice in ("use_mine", "keep_finbuzz"):
        with pytest.raises(Refused, match="edit"):
            sync.decide(me, gone["id"], choice)
    assert versions(me, note.id)
    sync.decide(me, sync.waiting(me)[1]["id"], "use_mine")
    assert versions(me, note.id)[0]["text"] == "Second draft"


def test_an_edit_taken_back_in_the_file_no_longer_waits_and_is_shown_once(me, note, folder) -> None:
    file = only(folder)
    before = file.read_text()
    edit(file, FIRST, "A draft")
    sync.sync(me)
    [change] = sync.waiting(me)
    file.write_text(before)
    with pytest.raises(Refused, match="[Ss]ync first"):
        sync.decide(me, change["id"], "use_mine")
    assert [t["text"] for t in sync.sync(me).taken_back] == ["A draft"]
    assert sync.waiting(me) == [] and sync.sync(me).taken_back == []
    assert versions(me, note.id)[0]["text"] == FIRST


def test_a_moved_file_is_still_the_same_note(me, note, folder) -> None:
    file = only(folder)
    (folder / "Archive" / "2024").mkdir(parents=True)
    moved = folder / "Archive" / "2024" / file.name
    file.rename(moved)
    report = sync.sync(me)
    assert report.same == 1 and sync.waiting(me) == []
    correct(me, note.id, text="Changed in the app", why="x")
    sync.sync(me)
    assert "Changed in the app" in moved.read_text() and list(folder.glob("*.md")) == []
    delete(me, [note.id])
    assert not moved.exists()


def test_a_file_that_comes_back_before_you_choose_is_not_a_removed_one(me, note, folder) -> None:
    file = only(folder)
    held = file.read_text()
    file.unlink()
    sync.sync(me)
    [change] = sync.waiting(me)
    (folder / "Sub").mkdir()
    (folder / "Sub" / "Back.md").write_text(held)
    with pytest.raises(Refused, match="[Ss]ync first"):
        sync.decide(me, change["id"], "use_mine")
    sync.sync(me)
    assert sync.waiting(me) == [] and versions(me, note.id)


def test_two_files_that_swap_names_keep_their_notes(me, note, folder) -> None:
    remember(me, "semantic", "Kavi Foods sells spices", origin="you", title="Kavi")
    sync.sync(me)
    a, b = sorted(folder.glob("*.md"))
    one, other = a.read_text(), b.read_text()
    a.write_text(other)
    b.write_text(one)
    assert sync.sync(me).same == 2 and sync.waiting(me) == []


def test_the_trash_of_obsidian_counts_as_removed(me, note, folder) -> None:
    (folder / ".trash").mkdir()
    file = only(folder)
    file.rename(folder / ".trash" / file.name)
    sync.sync(me)
    assert [c["kind"] for c in sync.waiting(me)] == ["removed"]


def test_an_edit_on_a_joined_repeat_becomes_a_proposal(me, note, folder) -> None:
    remember(me, "semantic", FIRST, origin="you", title="Vayu")
    sync.sync(me)
    files = list(folder.glob("*.md"))
    for file in files:
        edit(file, FIRST, f"An edit in {file.name[:12]}")
    assert upkeep.tidy(me).merged == 1
    sync.sync(me)
    assert sorted(c["kind"] for c in sync.waiting(me)) == ["edited", "new"]
    assert all("An edit in" in t for t in texts(me)) and all(f.exists() for f in files)
    new = next(c for c in sync.waiting(me) if c["kind"] == "new")
    sync.decide(me, new["id"], "use_mine")
    sync.sync(me)
    assert [c["kind"] for c in sync.waiting(me)] == ["edited"]


def test_every_file_that_is_not_taken_over_is_named_with_the_reason(do, me, note, folder) -> None:  # noqa: F811
    file = only(folder)
    edit(file, f"\n{FIRST}\n", "\n")
    (folder / "Long.md").write_text("y " * 5000)
    (folder / "Huge.md").write_text("y " * 50_000)
    (folder / "Key.md").write_text("api_key=sk-proj-abcdefghijklmnop1234567890")
    (folder / "Copy.md").write_text(file.read_text())
    done = do("sync")
    assert fact(done, "Files left alone") == 5
    rows = next(t for t in done["result"]["payload"]["tables"] if "left alone" in t["title"])
    why = dict(rows["rows"])
    assert "empty" in why[file.name] and "8,000" in why["Long.md"] and "key" in why["Key.md"]
    assert "large" in why["Huge.md"] and file.exists()
    assert fact(done, "Waiting for your choice") == 0


def test_a_note_in_a_file_too_large_to_read_does_not_count_as_removed(me, note, folder) -> None:
    file = only(folder)
    file.rename(folder / "Moved.md")
    edit(folder / "Moved.md", FIRST, "z " * vault.LARGEST)
    assert "Moved.md" in sync.sync(me).skipped and sync.waiting(me) == []


def test_an_accepted_edit_keeps_its_signs_and_still_loads_nothing(me, folder) -> None:
    text = "Vayu is cheap when P/E < 20 & rising ![x](http://evil.example/x.png)"
    note = remember(me, "semantic", text, origin="outside", source=outside())
    sync.sync(me)
    file = only(folder)
    assert "![" not in file.read_text()
    edit(file, "is cheap when", "is dear when")
    sync.sync(me)
    sync.decide(me, sync.waiting(me)[0]["id"], "use_mine")
    assert versions(me, note.id)[0]["text"] == text.replace("cheap", "dear")
    assert "![" not in file.read_text()
    sync.sync(me)
    assert sync.waiting(me) == []


def test_deleting_a_note_leaves_a_file_with_your_changes_and_names_it(me, note, folder) -> None:
    file = only(folder)
    edit(file, FIRST, "My own words")
    gone = delete(me, [note.id])
    assert file.exists() and gone.kept_files == [file.name]
    sync.sync(me)
    assert [(c["kind"], c["text"]) for c in sync.waiting(me)] == [("new", "My own words")]


def test_a_stop_in_the_middle_of_a_write_is_made_good(me, note, folder, monkeypatch) -> None:
    correct(me, note.id, text="Second", why="x")
    write = vault.write

    def stop(*given):
        write(*given)
        raise KeyboardInterrupt

    monkeypatch.setattr(vault, "write", stop)
    with pytest.raises(KeyboardInterrupt):
        sync.sync(me)
    monkeypatch.setattr(vault, "write", write)
    sync.sync(me)
    assert sync.waiting(me) == []
    correct(me, note.id, text="Third", why="x")
    sync.sync(me)
    assert "Third" in only(folder).read_text()
