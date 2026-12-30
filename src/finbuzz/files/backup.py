"""A copy of everything that is yours, and putting it back into an empty place.

The copy is one folder: the database, the key of your files and the files you put in by hand, each
encrypted with your password. Your `.env` is not in it: its keys can be made again.
"""

from __future__ import annotations

import base64
import json
import os
import secrets
import shutil
import subprocess
import tarfile
import tempfile
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import psycopg
from psycopg import sql

from finbuzz.core.cluster import OWNER, _program
from finbuzz.core.config import ROOT, Settings
from finbuzz.core.identity import MIN_PASSWORD
from finbuzz.core.migrate import MigrationChanged
from finbuzz.core.setup import prepare
from finbuzz.files import store
from finbuzz.files.sealed import PIECE, Damaged, Opener, Sealer, key_from

ABOUT, CONTENTS, DATABASE, KEY, FOLDERS = "about.json", "contents", "database", "key", "folders"
BY_HAND = ("import", "obsidian")
"""Folders beside the database that a person puts files in. The rest there can be made again."""
FORM = 1
HOW = """\
A backup of Finbuzz, encrypted with the password that was given for it. Without it nobody can open
this folder, and nobody can find the password again.

To put it back, on a computer where Finbuzz is installed and has no data yet:

    python -m finbuzz restore "the path of this folder"

The keys in the file .env are not in it.
"""
RESTORED = "Finbuzz was put back from a backup made while this was under way. Go on now, or stop it"
COUNTED = {
    "auth.users": "accounts", "public.theses": "trade ideas", "public.thesis_events":
    "journal entries", "public.memories": "notes", "public.files": "files", "public.runs": "runs",
    "public.portfolio_versions": "versions of portfolios",
}  # fmt: skip


class NotPossible(RuntimeError):
    """The backup or the place does not allow it. The text is for the person."""


@dataclass(frozen=True)
class Restored:
    counts: dict[str, int] = field(default_factory=dict)
    kept: tuple[str, ...] = ()
    """Files that were there already and stayed as they were."""


def backup(settings: Settings, into: Path, password: str) -> Path:
    """Writes a new folder inside `into` and reads all of it back. The database must run."""
    into = _outside(settings, into)
    if len(password) < MIN_PASSWORD:
        raise NotPossible(f"the password needs at least {MIN_PASSWORD} characters")
    salt = secrets.token_bytes(16)
    key = key_from(password, salt)
    done = into / f"finbuzz-{datetime.now():%Y-%m-%d-%H%M%S}"
    made = Path(tempfile.mkdtemp(dir=into, prefix=".finbuzz-unfinished-"))
    try:
        about = {"form": FORM, "salt": base64.b64encode(salt).decode(),
                 "made": datetime.now().astimezone().isoformat(timespec="seconds")}  # fmt: skip
        (made / ABOUT).write_text(json.dumps(about, indent=1) + "\n", encoding="utf-8")
        (made / "READ ME.txt").write_text(HOW, encoding="utf-8")
        contents, locked = _write_database(settings, made / DATABASE, key)
        _write_key(settings, made / KEY, key, locked)
        _write_folders(settings, made / FOLDERS, key)
        with Sealer(made / CONTENTS, key) as file:
            file.write(json.dumps(contents).encode())
        _read_back(made, key)
        made.rename(done)
    except BaseException:
        shutil.rmtree(made, ignore_errors=True)
        raise
    return done


def _outside(settings: Settings, into: Path) -> Path:
    into = into.expanduser().resolve()
    if not into.is_dir():
        raise NotPossible(f"there is no folder {into}")
    for home in (settings.finbuzz_data_dir.resolve(), ROOT):
        if into.is_relative_to(home):
            raise NotPossible(
                f"{into} is inside the folder of Finbuzz, so both would be lost together. Choose a "
                "folder elsewhere, best on another disk"
            )
    return into


def _pg(settings: Settings, program: str) -> tuple[list[str], dict[str, str]]:
    """The password goes along in the environment: other programs can read a command line."""
    cluster = settings.cluster
    env = {"PATH": os.environ.get("PATH", ""), "LC_ALL": "en_US.UTF-8",
           "PGPASSWORD": cluster.passwords[OWNER]}  # fmt: skip
    return [_program(program), "-h", str(cluster.socket_dir), "-U", OWNER], env


def _write_database(settings: Settings, path: Path, key: bytes) -> tuple[dict[str, list], bool]:
    """The dump and the contents of the tables are of the same moment, also while Finbuzz works.
    The second value says that something in it opens only with the key of the files."""
    command, env = _pg(settings, "pg_dump")
    with psycopg.connect(settings.owner_url) as conn, tempfile.TemporaryFile() as said:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        [moment] = conn.execute("SELECT pg_export_snapshot()").fetchone()
        command += ["-Fc", f"--snapshot={moment}", "-d", settings.finbuzz_database]
        with (
            subprocess.Popen(command, stdout=subprocess.PIPE, stderr=said, env=env) as dump,
            Sealer(path, key) as file,
        ):
            while part := dump.stdout.read(PIECE):
                file.write(part)
            if dump.wait():
                raise NotPossible(f"the database could not be copied: {_last_words(said)}")
        [locked] = conn.execute("SELECT auth.files_exist()").fetchone()
        return _contents(conn), locked


def _last_words(said) -> str:
    said.seek(0)
    return said.read().decode(errors="replace").strip()[-400:]


def _contents(conn: psycopg.Connection) -> dict[str, list]:
    """For each table the number of its rows, and a sum over everything in them."""
    conn.execute("SET LOCAL TIME ZONE 'UTC'")
    names = conn.execute(
        "SELECT schemaname, tablename FROM pg_tables "
        "WHERE schemaname NOT IN ('pg_catalog', 'information_schema') ORDER BY 1, 2"
    ).fetchall()
    found = {}
    for schema, table in names:
        rows, total = conn.execute(
            sql.SQL(
                "SELECT count(*), coalesce(sum(hashtextextended(x::text, 0)::numeric), 0)::text "
                "FROM {} x"
            ).format(sql.Identifier(schema, table))
        ).fetchone()
        found[f"{schema}.{table}"] = [rows, total]
    return found


def _write_key(settings: Settings, path: Path, key: bytes, needed: bool) -> None:
    held = settings.finbuzz_data_dir / store.KEY_FILE
    if needed and not held.exists():
        raise NotPossible(store.LOST)
    if held.exists() and held.stat().st_size != store.KEY_BYTES:
        raise NotPossible(store.damaged(held))
    with Sealer(path, key) as file:
        file.write(held.read_bytes() if held.exists() else b"")


def _write_folders(settings: Settings, path: Path, key: bytes) -> None:
    with Sealer(path, key) as file, tarfile.open(fileobj=file, mode="w|") as tar:
        for name in BY_HAND:
            folder = settings.finbuzz_data_dir / name
            for one in sorted(folder.rglob("*")) if folder.is_dir() else ():
                if one.is_file() and not one.is_symlink():
                    tar.add(one, arcname=f"{name}/{one.relative_to(folder)}", recursive=False)


def _read_back(folder: Path, key: bytes) -> None:
    """A full disk or a bad stick shows now, not on the day the backup is needed."""
    for name in (CONTENTS, DATABASE, KEY, FOLDERS):
        with Opener(folder / name, key) as file:
            while file.read(PIECE):
                pass


# Putting it back


def restore(settings: Settings, folder: Path, password: str) -> Restored:
    """Into an empty place only. When something goes wrong, the place is empty again."""
    folder = folder.expanduser().resolve()
    key = _key_of(folder, password)
    with Opener(folder / CONTENTS, key) as file:
        contents = json.loads(file.read())
    _read_back(folder, key)
    cluster, own_key = settings.cluster, settings.finbuzz_data_dir / store.KEY_FILE
    if (cluster.folder.exists() and any(cluster.folder.iterdir())) or own_key.exists():
        raise NotPossible(
            f"there is a Finbuzz with data in {settings.finbuzz_data_dir} already, and it was left "
            "as it is. A backup goes into an empty place: set FINBUZZ_DATA_DIR to a new folder"
        )
    made: list[Path] = []
    try:
        _put_database(settings, folder / DATABASE, key, contents)
        with Opener(folder / KEY, key) as file:
            _put_key(own_key, file.read())
        kept = _put_folders(settings, folder / FOLDERS, key, made)
    except BaseException:
        cluster.stop()
        shutil.rmtree(cluster.folder, ignore_errors=True)
        own_key.unlink(missing_ok=True)
        _take_away(made)
        raise
    return Restored({what: contents.get(t, [0])[0] for t, what in COUNTED.items()}, tuple(kept))


def _key_of(folder: Path, password: str) -> bytes:
    try:
        about = json.loads((folder / ABOUT).read_text(encoding="utf-8"))
        form, salt = about["form"], base64.b64decode(about["salt"], validate=True)
    except (OSError, ValueError, KeyError, TypeError):
        raise NotPossible(f"{folder} is not a backup of Finbuzz, or not a whole one") from None
    if form != FORM or len(salt) != 16:
        raise NotPossible("this backup was made by a newer Finbuzz. Update this one first")
    return key_from(password, salt)


def _put_database(settings: Settings, path: Path, key: bytes, contents: dict[str, list]) -> None:
    prepare(settings)  # Makes the server and the users that the tables belong to.
    name = sql.Identifier(settings.finbuzz_database)
    with psycopg.connect(settings.cluster.url(OWNER, "postgres"), autocommit=True) as admin:
        admin.execute(sql.SQL("DROP DATABASE {}").format(name))
        admin.execute(sql.SQL("CREATE DATABASE {}").format(name))
    command, env = _pg(settings, "pg_restore")
    command += ["--exit-on-error", "-d", settings.finbuzz_database]
    with (
        tempfile.TemporaryFile() as said,
        subprocess.Popen(command, stdin=subprocess.PIPE, stderr=said, env=env) as back,
        Opener(path, key) as file,
    ):
        try:
            while part := file.read(PIECE):
                back.stdin.write(part)
            back.stdin.close()
        except BrokenPipeError:
            pass  # It stopped with an error of its own, which is told below.
        if back.wait():
            raise NotPossible(f"the database could not be put back: {_last_words(said)}")
    with psycopg.connect(settings.owner_url) as conn:
        now = _contents(conn)
        if wrong := sorted(t for t in contents.keys() | now if contents.get(t) != now.get(t)):
            raise Damaged(f"these tables are not the same as in the backup: {', '.join(wrong)}")
        conn.execute("DELETE FROM auth.sessions")
        # Nothing goes on by itself after days or weeks. You say of each open run what it does.
        conn.execute(
            "UPDATE runs SET status = 'paused', wanted = NULL, resume_at = NULL, "
            "reason_code = 'restored', reason = %s "
            "WHERE status IN ('queued', 'running') OR (status = 'paused' AND "
            "(resume_at IS NOT NULL OR wanted IS NOT NULL))",
            (RESTORED,),
        )
    try:
        prepare(settings)  # What changed in Finbuzz since the backup.
    except MigrationChanged as error:
        raise NotPossible(f"this backup was made by a newer Finbuzz. Update this one first "
                          f"({error})") from None  # fmt: skip


def _put_key(path: Path, key: bytes) -> None:
    if not key:
        return  # There were no files yet.
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
        file.write(key)


def _put_folders(settings: Settings, path: Path, key: bytes, made: list[Path]) -> list[str]:
    """A file that is there already stays, whatever the backup says. `made` gets every file and
    folder that this adds."""
    kept, home = [], settings.finbuzz_data_dir
    with Opener(path, key) as file, tarfile.open(fileobj=file, mode="r|") as tar:
        for one in tar:
            place = home / one.name
            if place.exists():
                kept.append(one.name)
                continue
            folders = [home / p for p in reversed(place.relative_to(home).parents)]
            made += [p for p in folders if not p.exists()]
            made.append(place)
            tar.extract(one, home, filter="data")
    return kept


def _take_away(made: list[Path]) -> None:
    for one in reversed(made):
        with suppress(OSError):  # A folder that somebody put something in meanwhile stays.
            one.rmdir() if one.is_dir() else one.unlink(missing_ok=True)
