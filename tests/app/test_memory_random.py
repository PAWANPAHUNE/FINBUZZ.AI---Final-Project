"""Random work in Finbuzz and in Obsidian, with a stop after any single write. No word that a person
typed may vanish unless that person took it away, or was told.

A normal run plays the same first rounds each time, for at most 12 seconds. FINBUZZ_RANDOM=300 plays
300 rounds, however long they take, and FINBUZZ_RANDOM_FROM=1000 starts at another one.
"""

from __future__ import annotations

import contextlib
import os
import random
import shutil
import time

import pytest

from finbuzz.memory import Refused, Space, correct, delete, outlet, remember, sync, upkeep, vault
from finbuzz.memory.store import versions

from .memory_help import home  # noqa: F401

pytestmark = pytest.mark.usefixtures("home")
ROUNDS = int(os.environ.get("FINBUZZ_RANDOM", "0"))
NORMAL_ROUNDS, NORMAL_SECONDS = 25, 12
LONGEST = 16
FROM = int(os.environ.get("FINBUZZ_RANDOM_FROM", "0"))
APP = ("new", "repeat", "text", "title", "private", "private", "link", "tidy", "tidy", "delete")
FOLDER = ("f_body", "f_title", "f_long_title", "f_top", "f_top", "f_below",
          "rename", "move", "copy", "remove")  # fmt: skip
# Short orders that once lost words. The number picks the note or the file, the oldest being 0.
# The last step is stopped after its first write, then after its second, until it is through.
STORIES = {
    "a long title is taken": [("f_long_title", 0), ("sync", 0), ("use_mine", 0)],
    "lines at the top, then private": [("f_top", 0), ("sync", 0), ("private", 0), ("sync", 0)],
    "lines at the top, then deleted": [("f_top", 0), ("sync", 0), ("delete", 0)],
    "lines and text, then taken": [("f_top", 0), ("f_body", 0), ("sync", 0), ("use_mine", 0)],
    "a joined note is corrected": [("repeat", 0), ("tidy", 0), ("text", 1), ("tidy", 0)],
    "a joined note has an edit": [
        ("repeat", 0), ("sync", 0), ("f_body", 1), ("sync", 0), ("tidy", 0), ("use_mine", 0)],
    "a joined note has an edit, its first goes": [
        ("repeat", 0), ("sync", 0), ("f_body", 1), ("sync", 0), ("tidy", 0), ("delete", 0)],
    "both are kept, the first goes": [
        ("f_body", 0), ("sync", 0), ("keep_both", 0), ("sync", 0), ("delete", 0)],
    "both are kept": [("f_body", 0), ("sync", 0), ("keep_both", 0)],
    "the edit goes, lines stay": [
        ("f_top", 0), ("f_body", 0), ("sync", 0), ("keep_finbuzz", 0)],
    "edited there and here": [("f_body", 0), ("text", 0), ("sync", 0)],
}  # fmt: skip
CHOICES = ("use_mine", "keep_finbuzz", "keep_both")


class Stopped(Exception):
    pass


class World:
    """One person, one folder. Every word typed is a mark of its own, so it can be found again."""

    def __init__(self, db, owner, founder, folder, monkeypatch) -> None:
        self.db, self.owner, self.folder, self.patch = db, owner, folder, monkeypatch
        self.me = Space(db, founder.tenant_id)
        owner.execute("TRUNCATE memories, documents, entities, vault_changes, open_kinds CASCADE")
        shutil.rmtree(folder, ignore_errors=True)
        outlet.let_kinds(self.me, ["semantic", "temporal"])
        self.typed: dict[str, str] = {}
        self.given_up: set[str] = set()
        self.told = ""

    def mark(self, how: str) -> str:
        mark = f"w{len(self.typed):03d}zz"
        self.typed[mark] = how
        return mark

    def ask(self, sql: str, *given) -> list[tuple]:
        return [tuple(r) for r in self.owner.execute(sql, given).fetchall()]

    def files(self) -> list:
        """The oldest first. Their names hold ids, which are others in every run."""
        found = self.folder.rglob("*.md") if self.folder.exists() else []
        return sorted(found, key=lambda file: file.stat().st_mtime_ns)

    def notes(self) -> list:
        """The joined ones as well: an old page or file still names them."""
        return [r[0] for r in self.ask("SELECT id FROM memories ORDER BY created_at, id")]

    def seen(self) -> str:
        """What a person can still find: notes, what waits, files and what a page told."""
        rows = self.ask(
            "SELECT v.title || ' ' || v.text FROM memory_versions v JOIN memories m "
            "ON m.id = v.memory_id WHERE m.merged_into IS NULL UNION ALL "
            "SELECT title || ' ' || text FROM vault_changes WHERE status = 'waiting'"
        )
        return " ".join([*(r[0] for r in rows), *(f.read_text() for f in self.files()), self.told])

    def lost(self) -> list[str]:
        seen = self.seen()
        return [m for m in self.typed if m not in seen and m not in self.given_up]

    def give_up(self, text: str) -> None:
        """The person took this text away. What is found nowhere else went with it."""
        seen = self.seen()
        self.given_up |= {m for m in self.typed if m in text and m not in seen}


def stopping(world: World, at: int):
    """Stops right after the write number `at`: a file, or a finished transaction that wrote."""
    count = iter(range(1, 1000))

    def hit() -> None:
        if next(count) == at:
            raise Stopped

    write, remove, space = vault.write, vault.remove, world.db.space

    def writing(*given):
        done = write(*given)
        hit()
        return done

    def removing(files):
        left = remove(files)
        if files:
            hit()
        return left

    @contextlib.contextmanager
    def working(*given):
        with space(*given) as conn:
            yield conn
            sql = "SELECT pg_current_xact_id_if_assigned() IS NOT NULL AS wrote"
            wrote = conn.execute(sql).fetchone()["wrote"]
        if wrote:
            hit()

    @contextlib.contextmanager
    def patched():
        with world.patch.context() as patch:
            patch.setattr(vault, "write", writing)
            patch.setattr(vault, "remove", removing)
            patch.setattr(world.db, "space", working)
            yield

    return patched()


def play(world: World, step: str, r: int, stop: int) -> bool:
    """Does one step, and stops it after its write number `stop`. 0 lets it finish. True if it was
    stopped."""
    me, notes, files = world.me, world.notes(), world.files()

    def pick(some):
        return some[r % len(some)]

    if step.startswith("f_"):
        if files:
            _type(world, pick(files), step)
        return False
    if step in ("rename", "move", "copy", "remove"):
        if files:
            _by_hand(world, pick(files), step, r)
        return False
    work, taken = None, ""
    if step == "new":
        text = f"Vayu mill {world.mark(step)}"
        work = lambda: remember(me, "semantic", text, origin="you")  # noqa: E731
        taken = text
    elif step in CHOICES:
        if waiting := sync.waiting(me):
            change = pick(waiting)
            work = lambda: sync.decide(me, change["id"], step)  # noqa: E731
            if step == "keep_finbuzz":
                taken = f"{change['title']} {change['text']}"
            elif step == "use_mine" and change["kind"] == "removed":
                taken = _all_of(world, change["memory_id"])
    elif step in ("sync", "tidy"):
        work = (lambda: sync.sync(me)) if step == "sync" else (lambda: upkeep.tidy(me))
    elif notes:
        note = pick(notes)
        if step == "repeat":
            last = versions(me, note)[0]
            work = lambda: remember(  # noqa: E731
                me, "semantic", last["text"], title=last["title"], origin="you")  # fmt: skip
        elif step == "delete":
            work, taken = (lambda: delete(me, [note])), _all_of(world, note)
        else:
            part, words = {
                "text": ("text", "Kavi mill"),
                "title": ("title", "Name"),
                "link": ("text", "Asha Rao of Vayu"),
                "private": ("text", "I bought 500 INFY at 1400"),
            }[step]
            new = {part: f"{words} {world.mark(step)}"}
            work, taken = (lambda: correct(me, note, why="x", **new)), " ".join(new.values())
    if work is None:
        return False
    stopped, said_no = True, False
    with contextlib.suppress(Stopped), stopping(world, stop):
        try:
            done = work()
        except Refused:
            done, said_no = None, True
        stopped = False
        if said_no:
            pass
        elif step == "sync":
            world.told += str([done.taken_back, done.lines_gone])
        elif step == "delete":
            world.told += str([done.lines, done.kept_files])
    # Only the words this step was meant to take. Others that went with it are a fault, and so is a
    # new text that was called saved and cannot be found.
    if stopped or said_no or step in ("delete", *CHOICES):
        world.give_up(taken)
    return stopped


def _all_of(world: World, note) -> str:
    rows = world.ask("SELECT title || ' ' || text FROM memory_versions WHERE memory_id = %s UNION "
                     "ALL SELECT title || ' ' || text FROM vault_changes WHERE memory_id = %s",
                     note, note)  # fmt: skip
    return " ".join(r[0] for r in rows)


def _type(world: World, file, step: str) -> None:
    old, mark = file.read_text(), world.mark(step)
    if step == "f_body":
        new = old.replace(vault.BELOW, f"More {mark}\n\n{vault.BELOW}")
        new = new if new != old else f"{old}\nMore {mark}\n"
    elif step == "f_below":
        new = f"{old}\nBelow {mark}\n"
    elif step == "f_top":
        new = old.replace("\n", f"\nmine{mark}: {mark}\n", 1)
    else:
        long = "x" * 210 if step == "f_long_title" else ""
        lines = old.split("\n")
        heads = [i for i, line in enumerate(lines) if line.startswith("# ")]
        if not heads:
            world.typed.pop(mark)
            return
        lines[heads[0]] = f"# Head {long} {mark}"
        new = "\n".join(lines)
    file.write_text(new)
    world.give_up(old)


def _by_hand(world: World, file, step: str, r: int) -> None:
    if step == "remove":
        old = file.read_text()
        file.unlink()
        world.give_up(old)
        return
    (world.folder / "sub").mkdir(exist_ok=True)
    target = {
        "rename": file.with_name(f"R{r}.md"),
        "move": world.folder / "sub" / file.name,
        "copy": file.with_name(f"C{r % 7} {file.name}"[:200]),
    }[step]
    if target.exists():
        return
    if step == "copy":
        target.write_text(file.read_text())
    else:
        file.rename(target)


def next_step(world: World, luck: random.Random, last: str) -> tuple[str, int, int]:
    """Mostly what people do next: sync after a change, choose when something waits. Then the
    orders that lose words come up in a few rounds, and not in one of a thousand."""
    if last not in ("sync", *CHOICES) and luck.random() < 0.6:
        step = "sync"
    elif sync.waiting(world.me) and luck.random() < 0.5:
        step = luck.choice(CHOICES)
    elif len(world.notes()) < 2:
        step = luck.choice(("new", "repeat", *FOLDER))
    else:
        step = luck.choice((*APP, *FOLDER))
    return step, luck.randrange(1000), luck.choice((0, 0, 0, 1, 2, 3, 4, 5, 6))


def test_no_word_vanishes(db, owner, founder, home, monkeypatch) -> None:  # noqa: F811
    faults, started = [], time.monotonic()
    for seed in range(FROM, FROM + (ROUNDS or NORMAL_ROUNDS)):
        if not ROUNDS and time.monotonic() - started > NORMAL_SECONDS:
            break
        luck = random.Random(seed)
        world = World(db, owner, founder, home / "vault", monkeypatch)
        done: list[tuple[str, int, int]] = []
        for number in range(LONGEST + 2):
            if (
                number < 2 or number >= LONGEST
            ):  # it starts and ends with a sync that is not stopped
                step = ("new" if number == 0 else "sync", 0, 0)
            else:
                step = next_step(world, luck, done[-1][0])
            done.append(step)
            play(world, *step)
            if lost := world.lost():
                faults.append((seed, [world.typed[m] for m in lost], done))
                break
    assert not faults, "\n".join(map(str, faults))


@pytest.mark.parametrize("name", STORIES)
def test_no_word_vanishes_at_any_stop(db, owner, founder, home, monkeypatch, name) -> None:  # noqa: F811
    *before, (last, which) = STORIES[name]
    for stop in range(1, 30):
        world = World(db, owner, founder, home / "vault", monkeypatch)
        for step in (("new", 0), ("sync", 0), *before):
            play(world, *step, 0)
        stopped = play(world, last, which, stop)
        for number in range(3):
            lost = [world.typed[m] for m in world.lost()]
            assert not lost, f"stopped after write {stop}, {number} syncs later"
            play(world, "sync", 0, 0)
        if not stopped:
            return
    raise AssertionError("this step never ends")
