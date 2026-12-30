"""The Obsidian folder: both sides may write, nothing private goes in, nothing leaves the folder."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from finbuzz.memory import (
    Entity,
    Link,
    Refused,
    Space,
    correct,
    delete,
    recall,
    remember,
    sync,
    upkeep,
    vault,
)
from finbuzz.memory.places import places
from finbuzz.memory.store import versions

from .memory_help import home, let_out  # noqa: F401
from .test_memory_notes import outside

pytestmark = pytest.mark.usefixtures("home", "let_out")


@pytest.fixture
def me(db, founder) -> Space:
    return Space(db, founder.tenant_id)


@pytest.fixture
def folder(home) -> Path:  # noqa: F811
    return home / "vault"


def only(folder: Path) -> Path:
    [file] = folder.glob("*.md")
    return file


def edit(file: Path, old: str, new: str) -> None:
    text = file.read_text()
    assert old in text
    file.write_text(text.replace(old, new))


def test_a_note_becomes_a_page_with_links_and_stays_in_step(me, folder) -> None:
    link = Link(Entity("person", "Asha Rao"), "promoter of", Entity("company", "Vayu Power"))
    remember(me, "temporal", "Asha Rao runs Vayu Power", origin="you",
             title="Asha: *two* firms/roles", links=[link])  # fmt: skip
    assert sync.sync(me).written == 1
    text = only(folder).read_text()
    assert "# Asha: *two* firms/roles" in text and 'status: "user_stated"' in text
    assert "- [[Asha Rao]] promoter of [[Vayu Power]]" in text
    again = sync.sync(me)
    assert (again.written, again.same, sync.waiting(me)) == (0, 1, [])


def test_an_edit_comes_back_as_a_proposal_and_then_as_your_statement(me, folder) -> None:
    note = remember(me, "semantic", "Vayu Power is a mill", origin="finbuzz")
    sync.sync(me)
    edit(only(folder), "\nVayu Power is a mill\n", "\nVayu Power is a big mill\n")
    sync.sync(me)
    sync.sync(me)
    [change] = sync.waiting(me)
    assert not change["both"] and versions(me, note.id)[0]["text"] == "Vayu Power is a mill"
    sync.decide(me, change["id"], "use_mine")
    new, old = versions(me, note.id)
    assert (new["text"], new["status"]) == ("Vayu Power is a big mill", "user_stated")
    assert old["text"] == "Vayu Power is a mill"
    assert sync.sync(me).same == 1 and sync.waiting(me) == []


@pytest.mark.parametrize(
    ("choice", "notes", "in_file"),
    [
        ("use_mine", ["mine"], "mine"),
        ("keep_finbuzz", ["theirs"], "theirs"),
        ("keep_both", ["mine", "theirs"], "theirs"),
    ],
)
def test_when_both_sides_changed_nothing_is_lost_and_you_choose(
    me, folder, choice, notes, in_file
) -> None:
    note = remember(me, "semantic", "Vayu first", origin="you", title="Vayu")
    sync.sync(me)
    file = only(folder)
    edit(file, "Vayu first", "Vayu mine")
    correct(me, note.id, text="Vayu theirs", why="in the app")
    sync.sync(me)
    [change] = sync.waiting(me)
    assert change["both"] and (change["text"], change["now_text"]) == ("Vayu mine", "Vayu theirs")
    assert "Vayu mine" in file.read_text()
    sync.decide(me, change["id"], choice)
    found = {f.text for f in recall(me, "Vayu").found}
    assert found == {f"Vayu {n}" for n in notes}
    assert f"Vayu {in_file}" in file.read_text()
    sync.sync(me)
    assert sync.waiting(me) == []
    # Whatever you chose, no wording that was a note is gone from its history.
    assert {"Vayu first", "Vayu theirs"} <= {v["text"] for v in versions(me, note.id)}


def test_the_front_matter_cannot_raise_a_status_or_move_a_note(me, folder) -> None:
    note = remember(me, "semantic", "Vayu may be weak", origin="model")
    sync.sync(me)
    edit(only(folder), 'status: "model_view"', 'status: "checked"')
    sync.sync(me)
    assert sync.waiting(me) == [] and versions(me, note.id)[0]["status"] == "model_view"


def test_a_new_file_becomes_a_note_only_when_you_say_so(me, folder) -> None:
    folder.mkdir()
    (folder / "Idea.md").write_text("Look at Vayu Power after the results")
    sync.sync(me)
    [change] = sync.waiting(me)
    assert change["kind"] == "new" and recall(me, "Vayu Power").found == []
    sync.decide(me, change["id"], "use_mine")
    [found] = recall(me, "Vayu Power").found
    assert (found.title, found.status) == ("Idea", "user_stated")
    sync.sync(me)
    assert sync.waiting(me) == [] and len(list(folder.glob("*.md"))) == 1
    (folder / "Other.md").write_text("Private diary")
    sync.sync(me)
    [change] = sync.waiting(me)
    sync.decide(me, change["id"], "keep_finbuzz")
    sync.sync(me)
    assert sync.waiting(me) == [] and (folder / "Other.md").exists()


def test_a_removed_file_asks_and_can_come_back(me, folder) -> None:
    note = remember(me, "semantic", "Vayu Power is a mill", origin="you")
    sync.sync(me)
    only(folder).unlink()
    sync.sync(me)
    [change] = sync.waiting(me)
    sync.decide(me, change["id"], "keep_finbuzz")
    assert "is a mill" in only(folder).read_text()
    only(folder).unlink()
    sync.sync(me)
    sync.decide(me, sync.waiting(me)[0]["id"], "use_mine")
    assert versions(me, note.id) == []


def test_a_renamed_file_is_still_the_same_note_and_goes_with_it(me, folder) -> None:
    note = remember(me, "semantic", "Vayu Power is a mill", origin="you")
    sync.sync(me)
    only(folder).rename(folder / "My mill.md")
    assert sync.sync(me).same == 1 and sync.waiting(me) == []
    (folder / "Copy.md").write_text((folder / "My mill.md").read_text())
    delete(me, [note.id])
    assert list(folder.glob("*")) == []


@pytest.mark.parametrize(
    "text",
    ["I own 200 shares of Vayu Power", "Folio no 1234567", "My PAN is ABCDE1234F",
     "Account 123456789012"],
)  # fmt: skip
def test_nothing_private_is_ever_written(me, folder, text) -> None:
    remember(me, "semantic", text, origin="you", privacy="public")
    assert sync.sync(me).held_back == 1
    assert not folder.exists() or list(folder.iterdir()) == []


def test_a_note_that_becomes_private_leaves_the_folder(me, folder) -> None:
    note = remember(me, "semantic", "Vayu Power is a mill", origin="you")
    sync.sync(me)
    correct(me, note.id, text="I own 200 shares of Vayu Power", why="bought")
    sync.sync(me)
    assert list(folder.iterdir()) == []


def test_links_and_odd_files_are_not_read_or_written(me, folder, tmp_path) -> None:
    folder.mkdir()
    secret = tmp_path / "secret.txt"
    secret.write_text("not yours")
    (folder / "Link.md").symlink_to(secret)
    os.link(secret, folder / "Second name.md")
    (folder / "Big.md").write_text("x" * (vault.LARGEST + 1))
    (folder / "Bytes.md").write_bytes(b"\xff\xfe\x00")
    (folder / "Folder.md").mkdir()
    (folder / ".hidden.md").write_text("hidden")
    report = sync.sync(me)
    assert sorted(report.skipped) == [
        "Big.md", "Bytes.md", "Folder.md", "Link.md", "Second name.md",
    ]  # fmt: skip
    assert sync.waiting(me) == [] and secret.read_text() == "not yours"
    assert vault.write("Link.md", "x", None) is False and secret.read_text() == "not yours"


@pytest.mark.parametrize(
    "name", ["../out.md", "/etc/x.md", "a/../b.md", ".trash/b.md", ".env", "note.txt"]
)
def test_no_path_outside_the_folder(name) -> None:
    with pytest.raises(Refused):
        vault.write(name, "x", None)
    with pytest.raises(Refused):
        vault.remove({name: ""})


def test_a_folder_that_is_a_link_is_refused(me, monkeypatch, tmp_path) -> None:
    (tmp_path / "real").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "real")
    monkeypatch.setenv("FINBUZZ_OBSIDIAN_DIR", str(tmp_path / "link"))
    places.cache_clear()
    with pytest.raises(Refused, match="is a link"):
        sync.sync(me)


def test_a_title_cannot_become_a_path_and_outside_text_loads_nothing(me, folder) -> None:
    remember(me, "semantic", "![x](http://evil.example/?q=1) <img src=x>", origin="outside",
             title="../../etc/passwd", source=outside())  # fmt: skip
    sync.sync(me)
    file = only(folder)
    assert file.parent == folder and "![" not in file.read_text() and "<img" not in file.read_text()


def test_a_key_typed_in_obsidian_is_not_taken_over(me, folder) -> None:
    folder.mkdir()
    (folder / "Keys.md").write_text("api_key=sk-proj-abcdefghijklmnop1234567890")
    sync.sync(me)
    assert sync.waiting(me) == []


def test_a_file_changed_during_the_sync_is_left_alone(me, folder) -> None:
    remember(me, "semantic", "Vayu Power is a mill", origin="you")
    sync.sync(me)
    file = only(folder)
    seen = vault.digest(file.read_text())
    file.write_text("typed a moment ago")
    assert vault.write(file.name, "from Finbuzz", seen) is False
    assert file.read_text() == "typed a moment ago"


def test_the_file_of_a_merged_repeat_goes(me, folder) -> None:
    remember(me, "semantic", "Vayu Power is a mill", origin="you")
    remember(me, "semantic", "Vayu  Power is a mill.", origin="you")
    sync.sync(me)
    assert len(list(folder.glob("*.md"))) == 2
    upkeep.tidy(me)
    sync.sync(me)
    assert "Vayu Power is a mill" in only(folder).read_text()
