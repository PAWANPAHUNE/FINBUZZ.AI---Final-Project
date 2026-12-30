"""A backup is whole, tells nobody anything, and comes back exactly as it was."""

from __future__ import annotations

import shutil
import tarfile
import tempfile
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from psycopg.rows import dict_row

from finbuzz import __main__ as program
from finbuzz.core import identity
from finbuzz.core.config import Settings
from finbuzz.core.db import Database
from finbuzz.files import backup, sealed, store
from finbuzz.files.backup import NotPossible
from finbuzz.files.sealed import PIECE, Damaged, Opener, Sealer
from finbuzz.harness import runs

from . import portfolio_help
from .conftest import PASSWORD
from .portfolio_help import TYPED, saved
from .service_help import run_capability
from .test_rvb_kept import _bought, market  # noqa: F401

SECRET = "a long password of the backup"
CSV = b"Symbol,Quantity\nINFY,4321\n"


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    """The real cost of a guess is measured once, in the test of the key."""
    monkeypatch.setattr(backup, "key_from", lambda word, salt: (word.encode() + salt)[-32:])


@pytest.fixture
def home(settings, db, founder, market) -> Iterator[Settings]:  # noqa: F811
    """A Finbuzz in use: a trade, a note, a file with a password, a file put in by hand."""
    store.use(settings.finbuzz_data_dir)
    one, deal = _bought(db, founder, market)
    run_capability(db, founder, "journal.entry", {"idea": one, "deal": deal}, data=market)
    run_capability(db, founder, "memory.save", {"text": "Never average down"}, data=market)
    store.save(db, founder, "mine.csv", CSV, password="of the file")
    runs.ask(db, founder, "What is a stop?")
    folder = settings.finbuzz_data_dir / "import" / "nse"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "made-up.csv").write_bytes(CSV * 3)
    yield settings
    shutil.rmtree(settings.finbuzz_data_dir / "import")
    store.use(settings.finbuzz_data_dir)


@pytest.fixture
def empty() -> Iterator[Settings]:
    """Another computer. The path is short, because the full name of a socket must be."""
    folder = Path(tempfile.mkdtemp(prefix="fb-", dir="/tmp"))
    made = Settings(_env_file=None, finbuzz_data_dir=folder)
    yield made
    made.cluster.stop()
    shutil.rmtree(folder)


def tables(settings: Settings) -> dict[str, list]:
    with psycopg.connect(settings.owner_url) as conn:
        names = [n for (n,) in conn.execute(
            "SELECT format('%I.%I', schemaname, tablename) FROM pg_tables "
            "WHERE schemaname NOT IN ('pg_catalog', 'information_schema') ORDER BY 1"
        )]  # fmt: skip
        return {
            n: conn.execute(f"SELECT x::text FROM {n} x ORDER BY 1").fetchall()  # noqa: S608
            for n in names
        }


def test_everything_comes_back_in_an_empty_place(home, empty, tmp_path, founder):
    before = tables(home)
    made = backup.backup(home, tmp_path, SECRET)

    back = backup.restore(empty, made, SECRET)

    after = tables(empty)
    assert before.keys() == after.keys()
    different = {n for n in before if before[n] != after[n]}
    assert different <= {"public.runs", "auth.sessions"}, different
    assert len(before["public.runs"]) == len(after["public.runs"])
    assert back.counts["accounts"] == 1 and back.counts["trade ideas"] == 1
    assert back.counts["journal entries"] == 2 and back.counts["files"] == 1 and back.kept == ()
    by_hand = "import/nse/made-up.csv"
    assert (empty.finbuzz_data_dir / by_hand).read_bytes() == CSV * 3
    again = Database(empty.app_url)
    again.open()
    try:
        store.use(empty.finbuzz_data_dir)
        [file] = store.recent(again, founder.tenant_id)
        held = store.read(again, founder.tenant_id, file.id)
        assert (held.content, held.password) == (CSV, "of the file")
        token = identity.sign_in(again, founder.email, PASSWORD)
        assert identity.read_session(again, token).id == founder.id
        # It is a whole Finbuzz: it takes new work, under the same rules.
        runs.ask(again, founder, "And a target?")
        waiting = [r for r in runs.recent(again, founder) if r["status"] == "paused"]
        assert [(r["title"], r["reason_code"]) for r in waiting] == [
            ("What is a stop?", "restored")
        ]
        assert runs.steer(again, founder, waiting[0]["id"], "resume")
    finally:
        again.close()


def test_nothing_in_a_backup_can_be_read(home, tmp_path, founder):
    made = backup.backup(home, tmp_path, SECRET)
    assert oct(made.stat().st_mode & 0o777) == "0o700"
    whole = b"".join(p.read_bytes() for p in made.iterdir())
    key = (home.finbuzz_data_dir / store.KEY_FILE).read_bytes()
    for word in (b"INFY", b"average down", founder.email.encode(), key, SECRET.encode(), b"PGDMP",
                 b"made-up"):  # fmt: skip
        assert word not in whole, word
    assert sorted(p.name for p in tmp_path.iterdir()) == [made.name]


@pytest.mark.parametrize("where", ["", "import", "missing"])
def test_a_bad_place_for_a_backup_is_refused(home, where, tmp_path):
    place = tmp_path / where if where == "missing" else home.finbuzz_data_dir / where
    with pytest.raises(NotPossible, match="no folder" if where == "missing" else "lost together"):
        backup.backup(home, place, SECRET)


def test_a_short_password_is_refused(home, tmp_path):
    with pytest.raises(NotPossible, match="at least 12"):
        backup.backup(home, tmp_path, "short")
    assert list(tmp_path.iterdir()) == []


def test_a_backup_that_fails_leaves_nothing(home, tmp_path, monkeypatch):
    def full(*_):
        raise OSError("no space left")

    monkeypatch.setattr(backup, "_write_folders", full)
    with pytest.raises(OSError):
        backup.backup(home, tmp_path, SECRET)
    assert list(tmp_path.iterdir()) == []


def _cut(path: Path) -> None:
    path.write_bytes(path.read_bytes()[:-20])


def _flip(path: Path) -> None:
    held = bytearray(path.read_bytes())
    held[len(held) // 2] ^= 1
    path.write_bytes(held)


@pytest.mark.parametrize("harm", [_cut, _flip, Path.unlink])
@pytest.mark.parametrize("part", ["contents", "database", "key", "folders"])
def test_a_damaged_backup_is_said_before_anything_is_made(home, empty, tmp_path, harm, part):
    made = backup.backup(home, tmp_path, SECRET)
    harm(made / part)
    with pytest.raises(Damaged, match=part):
        backup.restore(empty, made, SECRET)
    assert list(empty.finbuzz_data_dir.iterdir()) == []


def test_a_wrong_password_and_a_wrong_folder_are_said(home, empty, tmp_path):
    made = backup.backup(home, tmp_path, SECRET)
    with pytest.raises(Damaged, match="the password is not the one"):
        backup.restore(empty, made, SECRET + "x")
    with pytest.raises(NotPossible, match="is not a backup"):
        backup.restore(empty, tmp_path, SECRET)


def test_a_finbuzz_with_data_is_never_written_over(home, empty, tmp_path):
    made = backup.backup(home, tmp_path, SECRET)
    before = tables(home)
    with pytest.raises(NotPossible, match="was left as it is"):
        backup.restore(home, made, SECRET)
    assert tables(home) == before
    (empty.finbuzz_data_dir / store.KEY_FILE).write_bytes(b"k" * 32)
    with pytest.raises(NotPossible, match="was left as it is"):
        backup.restore(empty, made, SECRET)
    assert (empty.finbuzz_data_dir / store.KEY_FILE).read_bytes() == b"k" * 32


def test_a_table_that_came_back_differently_is_found_and_taken_away(
    home, empty, tmp_path, monkeypatch
):
    real = backup._contents
    monkeypatch.setattr(
        backup, "_contents", lambda conn: {**real(conn), "public.theses": [1, "another sum"]}
    )
    made = backup.backup(home, tmp_path, SECRET)
    monkeypatch.setattr(backup, "_contents", real)
    with pytest.raises(Damaged, match="public.theses"):
        backup.restore(empty, made, SECRET)
    assert not empty.cluster.folder.exists() and not (empty.finbuzz_data_dir / "files.key").exists()


def test_a_failure_in_the_middle_leaves_no_half_of_the_files(home, empty, tmp_path, monkeypatch):
    made = backup.backup(home, tmp_path, SECRET)
    mine = empty.finbuzz_data_dir / "import" / "mine.csv"
    mine.parent.mkdir()
    mine.write_text("mine")
    real = tarfile.TarFile.extract

    def full(self, one, *args, **more):
        real(self, one, *args, **more)
        raise OSError("no space left")

    monkeypatch.setattr(tarfile.TarFile, "extract", full)
    with pytest.raises(OSError):
        backup.restore(empty, made, SECRET)
    left = [p.relative_to(empty.finbuzz_data_dir) for p in empty.finbuzz_data_dir.rglob("*")]
    assert sorted(map(str, left)) == ["import", "import/mine.csv"]
    monkeypatch.setattr(tarfile.TarFile, "extract", real)
    assert backup.restore(empty, made, SECRET).kept == ()


def test_a_file_that_is_there_already_stays(home, empty, tmp_path):
    made = backup.backup(home, tmp_path, SECRET)
    mine = empty.finbuzz_data_dir / "import/nse/made-up.csv"
    mine.parent.mkdir(parents=True)
    mine.write_text("mine")
    assert backup.restore(empty, made, SECRET).kept == ("import/nse/made-up.csv",)
    assert mine.read_text() == "mine"


def test_the_commands_ask_for_the_password_and_say_what_came_back(
    home, empty, tmp_path, monkeypatch, capsys
):
    asked = []
    monkeypatch.setattr(program.getpass, "getpass", lambda says: asked.append(says) or SECRET)
    program.backup(home, tmp_path)
    [made] = tmp_path.iterdir()
    program.restore(empty, made)
    said = capsys.readouterr().out
    assert len(asked) == 3 and "read back" in said and "1 accounts, 1 trade ideas" in said
    assert not empty.cluster.running() and home.cluster.running()


def test_a_wrong_folder_of_data_makes_no_empty_finbuzz(empty, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(program, "Settings", lambda: empty)
    for command in (["backup", str(tmp_path)], ["set-password", "a@example.com"]):
        monkeypatch.setattr("sys.argv", ["finbuzz", *command])
        assert program.main() == 1 and "there is no Finbuzz in" in capsys.readouterr().err
    assert list(empty.finbuzz_data_dir.iterdir()) == []


def test_a_full_disk_is_said_in_plain_words(home, tmp_path, monkeypatch, capsys):
    def full(*_):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(program, "Settings", lambda: home)
    monkeypatch.setattr(program.getpass, "getpass", lambda says: SECRET)
    monkeypatch.setattr(backup, "_write_folders", full)
    monkeypatch.setattr("sys.argv", ["finbuzz", "backup", str(tmp_path)])
    assert program.main() == 1 and "No space left" in capsys.readouterr().err


# The key


def test_without_its_key_finbuzz_says_so_and_makes_no_other(home, db, founder, monkeypatch):
    key = home.finbuzz_data_dir / store.KEY_FILE
    kept = key.read_bytes()
    key.unlink()
    store._load.cache_clear()
    [file] = store.recent(db, founder.tenant_id)
    try:
        for do in (
            lambda: store.save(db, founder, "b.csv", CSV),
            lambda: store.read(db, founder.tenant_id, file.id),
        ):
            with pytest.raises(store.KeyLost, match="no new key was made"):
                do()
        monkeypatch.setattr(program, "_child", lambda *_: pytest.fail("it started"))
        with pytest.raises(store.KeyLost):
            program.serve(home, 8123)
        assert not key.exists()
    finally:
        key.write_bytes(kept)
        key.chmod(0o600)
        store._load.cache_clear()


def test_saved_portfolios_alone_need_the_key_in_a_backup(settings, db, founder, tmp_path):
    store.use(settings.finbuzz_data_dir)
    web = Database(settings.app_url)
    web.open()
    saved(db, web, founder, holdings=TYPED)
    web.close()
    key = settings.finbuzz_data_dir / store.KEY_FILE
    kept = key.read_bytes()
    assert backup.backup(settings, tmp_path, SECRET)
    key.unlink()
    try:
        with pytest.raises(NotPossible, match="key"):
            backup.backup(settings, tmp_path, SECRET)
    finally:
        key.write_bytes(kept)


def test_a_draft_that_waits_for_your_yes_needs_the_key_too(settings, db, founder, tmp_path):
    store.use(settings.finbuzz_data_dir)
    given = {"name": "Main", "holdings": TYPED}
    run = run_capability(db, founder, "portfolio.save", given, data=portfolio_help.market())
    assert run["status"] == "paused"
    key = settings.finbuzz_data_dir / store.KEY_FILE
    kept = key.read_bytes()
    key.unlink()
    store._load.cache_clear()
    try:
        with pytest.raises(store.KeyLost):
            store.save(db, founder, "b.csv", CSV)
        with pytest.raises(NotPossible, match="key"):
            backup.backup(settings, tmp_path, SECRET)
        assert not key.exists()
        key.write_bytes(kept[:20])
        with pytest.raises(NotPossible, match="damaged"):
            backup.backup(settings, tmp_path, SECRET)
    finally:
        key.write_bytes(kept)
        key.chmod(0o600)
        store._load.cache_clear()


def test_the_page_says_that_the_key_is_lost(home, client, founder):
    from .test_rvb_kept import ORIGIN, _browser

    key = home.finbuzz_data_dir / store.KEY_FILE
    kept = key.read_bytes()
    browser = _browser(client, founder)
    key.unlink()
    store._load.cache_clear()
    try:
        sent = {"file": ("b.csv", CSV)}
        reply = browser.post("/files", files=sent, headers=ORIGIN)
        assert reply.status_code == 503 and "no new key was made" in reply.text
    finally:
        key.write_bytes(kept)
        key.chmod(0o600)
        store._load.cache_clear()


def test_another_users_files_count_too(settings, owner, db, founder):
    with psycopg.connect(settings.app_url, row_factory=dict_row) as conn:
        store.use(settings.finbuzz_data_dir)
        assert conn.execute("SELECT auth.files_exist() AS some").fetchone()["some"] is False
        store.save(db, founder, "a.csv", CSV)
        assert conn.execute("SELECT count(*) AS n FROM files").fetchone()["n"] == 0
        assert conn.execute("SELECT auth.files_exist() AS some").fetchone()["some"] is True


# The encryption


@pytest.mark.parametrize("size", [0, 1, PIECE - 1, PIECE, PIECE + 1, 3 * PIECE + 5])
def test_what_is_sealed_comes_out_the_same(tmp_path, size):
    data = (b"0123456789" * (size // 10 + 1))[:size]
    with Sealer(tmp_path / "a", b"k" * 32) as file:
        for at in range(0, size, 700_001):
            file.write(data[at : at + 700_001])
    with Opener(tmp_path / "a", b"k" * 32) as file:
        assert file.read(10) == data[:10] and file.read() == data[10:]


def test_a_piece_cannot_be_moved_dropped_or_renamed(tmp_path):
    with Sealer(tmp_path / "a", b"k" * 32) as file:
        file.write(b"x" * (2 * PIECE + 9))
    held, piece = (tmp_path / "a").read_bytes(), PIECE + 16
    start, one, two, last = (
        held[:7],
        held[7 : 7 + piece],
        held[7 + piece : 7 + 2 * piece],
        held[-25:],
    )
    for wrong in (start + two + one + last, start + one + last, start + one + two, start):
        (tmp_path / "a").write_bytes(wrong)
        with Opener(tmp_path / "a", b"k" * 32) as file, pytest.raises(Damaged):
            file.read()
    (tmp_path / "b").write_bytes(held)
    with Opener(tmp_path / "b", b"k" * 32) as file, pytest.raises(Damaged):
        file.read()


def test_a_file_left_with_an_error_is_never_whole(tmp_path):
    with pytest.raises(ValueError), Sealer(tmp_path / "a", b"k" * 32) as file:
        file.write(b"half")
        raise ValueError
    with Opener(tmp_path / "a", b"k" * 32) as file, pytest.raises(Damaged):
        file.read()


def test_the_key_comes_slowly_from_the_password_and_the_salt():
    one = sealed.key_from("word", b"s" * 16)
    assert len(one) == 32 and one != sealed.key_from("word", b"t" * 16)
    assert one != sealed.key_from("other", b"s" * 16) and one == sealed.key_from("word", b"s" * 16)
