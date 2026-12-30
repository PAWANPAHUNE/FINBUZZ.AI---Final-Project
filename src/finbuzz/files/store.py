"""The file store. Bytes are encrypted before they reach the database.

The key is one file in the data folder that only this account can read. Each file is bound to its
owner and its id, so an encrypted content cannot be moved to another file or person. A password
for a locked statement is kept the same way: it never goes into a run, a log or a command line.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

import psycopg
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from psycopg.types.json import Jsonb

from finbuzz.core import audit
from finbuzz.core.contracts import Rights, SourceRef
from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.files import kinds

MOST_BYTES = 50 * 2**20
"""The annual report of a bank can have more than 30 MB."""
MOST_IN_ALL = 500 * 2**20
MOST_PASSWORD = 128
KEY_FILE = "files.key"
Privacy = Literal["local", "model"]
_NONCE = 12
_DATASET = re.compile(r"your \w+ file [0-9a-f]{8}")
"""What `source` writes. Migration 0019 finds the rows of a file by it."""
_folder: Path | None = None
_SHOWN = "id, name, kind, size, sha256, privacy, run_id, created_at, password IS NOT NULL AS locked"


LOST = (
    f"the key of your files is missing: {KEY_FILE} in the data folder of Finbuzz. Without it "
    "nobody can open the files that are saved here, so no new key was made. Put it back, or put a "
    "backup back with: python -m finbuzz restore"
)


KEY_BYTES = 32


class KeyLost(RuntimeError):
    """There are files and no key for them. The text is for the person."""

    def __init__(self) -> None:
        super().__init__(LOST)


class Locked(RuntimeError):
    """A sealed value does not open here. The text may be shown to the user."""


class NoFile(LookupError):
    """There is no such file in this user's space."""


@dataclass(frozen=True)
class File:
    id: UUID
    name: str
    kind: kinds.Kind
    size: int
    sha256: str
    privacy: Privacy
    run_id: UUID | None
    created_at: datetime
    locked: bool
    """A password was given with it."""


@dataclass(frozen=True)
class Opened:
    about: File
    content: bytes
    password: str = ""

    def __repr__(self) -> str:  # Neither content nor password may reach a log.
        return f"Opened({self.about.id})"


def use(folder: Path) -> None:
    """Says where the key is. Called once when a program starts."""
    global _folder
    _folder = Path(folder).resolve()


def save(
    db: Database, owner: User, name: str, content: bytes, *, privacy: Privacy = "local",
    password: str = "", run_id: UUID | None = None, once: bool = False,
    made_from: Sequence[dict] = (),
) -> File:  # fmt: skip
    """Raises `kinds.Refused` with a plain reason. A file made by a run may be of any kind, and
    `made_from` holds its sources (services/rights.py `saved`): it is never more open than they.
    `once`: the same upload again within a minute, such as a second press, gives the first file."""
    if len(content) > MOST_BYTES:
        raise kinds.Refused(f"the file is larger than {MOST_BYTES // 2**20} MB")
    if len(password) > MOST_PASSWORD:
        raise kinds.Refused("the password is too long")
    kind = _kind(content, made=run_id is not None)
    with db.space(owner.tenant_id) as conn:
        need_key(conn, make=True)
    new = uuid4()
    locked = _encrypt(password.encode(), owner.tenant_id, new, "password") if password else None
    digest = hashlib.sha256(content).hexdigest()
    with db.space(owner.tenant_id) as conn:
        _take_turns(conn)
        if once and (first := _just_sent(conn, owner, clean_name(name), digest, privacy, password)):
            return first
        _check_room(conn, len(content))
        row = conn.execute(
            "INSERT INTO files (id, tenant_id, user_id, run_id, name, kind, size, sha256, privacy, "
            f"content, password, made_from) VALUES ({', '.join(['%s'] * 12)}) RETURNING {_SHOWN}",
            (new, owner.tenant_id, owner.id, run_id, clean_name(name), kind, len(content),
             digest, privacy,
             _encrypt(content, owner.tenant_id, new, "content"), locked, Jsonb(list(made_from))),
        ).fetchone()  # fmt: skip
        audit.record(conn, owner, "file.save", str(new))
    return File(**row)


def _kind(content: bytes, *, made: bool) -> kinds.Kind:
    try:
        return kinds.find(content)
    except kinds.Refused:
        if made and content:
            return "other"
        raise


def _take_turns(conn: psycopg.Connection) -> None:
    """Two uploads at once cannot pass the limit together, and the second sees the first."""
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(current_tenant()::text, 7))")


def _just_sent(
    conn, owner: User, name: str, digest: str, privacy: Privacy, password: str
) -> File | None:
    row = conn.execute(
        f"SELECT {_SHOWN}, password FROM files WHERE user_id = %s AND name = %s AND sha256 = %s "
        "AND privacy = %s AND run_id IS NULL AND created_at > now() - interval '1 minute' "
        "ORDER BY created_at DESC LIMIT 1",
        (owner.id, name, digest, privacy),
    ).fetchone()
    if row is None:
        return None
    locked = row.pop("password")
    old = _decrypt(locked, owner.tenant_id, row["id"], "password").decode() if locked else ""
    return File(**row) if old == password else None


def _check_room(conn: psycopg.Connection, size: int) -> None:
    held = conn.execute("SELECT coalesce(sum(size), 0) AS size FROM files").fetchone()["size"]
    if held + size > MOST_IN_ALL:
        raise kinds.Refused(
            f"your files would take more than {MOST_IN_ALL // 2**20} MB. Delete some first"
        )


def recent(db: Database, tenant_id: UUID, most: int = 200) -> list[File]:
    with db.space(tenant_id) as conn:
        rows = conn.execute(
            f"SELECT {_SHOWN} FROM files ORDER BY created_at DESC LIMIT %s", (most,)
        ).fetchall()
    return [File(**r) for r in rows]


def read(db: Database, tenant_id: UUID, file_id: UUID) -> Opened:
    with db.space(tenant_id) as conn:
        row = conn.execute(
            f"SELECT {_SHOWN}, content, password FROM files WHERE id = %s", (file_id,)
        ).fetchone()
    if row is None:
        raise NoFile("there is no such file. It may have been deleted")
    content, password = row.pop("content"), row.pop("password")
    return Opened(
        File(**row), _decrypt(content, tenant_id, file_id, "content"),
        _decrypt(password, tenant_id, file_id, "password").decode() if password else "",
    )  # fmt: skip


def set_privacy(db: Database, owner: User, file_id: UUID, privacy: Privacy) -> bool:
    """Raises `kinds.Refused` for a file that Finbuzz made from something that is still closed."""
    with db.space(owner.tenant_id) as conn:
        # The file it was made from cannot close between the question and the answer.
        conn.execute("SELECT pg_advisory_xact_lock(rule_of_files())")
        if privacy == "model" and (shut := _closed_in(conn, file_id)):
            raise kinds.Refused(
                f"this file was made from {', '.join(shut)}, which no model may read. So it stays "
                "on this computer too"
            )
        done = conn.execute(
            "UPDATE files SET privacy = %s WHERE id = %s RETURNING id", (privacy, file_id)
        ).fetchone()
        if done:
            audit.record(conn, owner, f"file.privacy.{privacy}", str(file_id))
    return done is not None


def _closed_in(conn: psycopg.Connection, file_id: UUID) -> list[str]:
    row = conn.execute(
        "SELECT rule_now(made_from) AS rests_on FROM files WHERE id = %s", (file_id,)
    ).fetchone()
    shut = [s for s in row["rests_on"] if not s["rights"]["ai_process"]] if row else []
    return sorted({s["dataset"] if s["provider"] == "you" else s["provider"] for s in shut})


def delete(db: Database, owner: User, file_id: UUID) -> bool:
    with db.space(owner.tenant_id) as conn:
        return delete_in(conn, owner, file_id)


def delete_in(conn: psycopg.Connection, owner: User, file_id: UUID) -> bool:
    """In a transaction that deletes more than the file."""
    done = conn.execute("DELETE FROM files WHERE id = %s RETURNING id", (file_id,)).fetchone()
    if done:
        audit.record(conn, owner, "file.delete", str(file_id))
    return done is not None


def about(db: Database, owner: User, file_id: UUID) -> File | None:
    with db.space(owner.tenant_id) as conn:
        row = conn.execute(f"SELECT {_SHOWN} FROM files WHERE id = %s", (file_id,)).fetchone()
    return File(**row) if row else None


def source(file: File) -> SourceRef:
    """The file as a source. Its privacy label decides whether a model may see what is in it."""
    return SourceRef(
        provider="you", dataset=f"your {file.kind} file {str(file.id)[:8]}",
        retrieved_at=file.created_at, licence_id="own", hash=file.sha256,
        rights=Rights(
            store=True, display_owner=True, derive=True, ai_process=file.privacy == "model"
        ),
    )  # fmt: skip


def text_of(ref: SourceRef, may_read: bool) -> SourceRef:
    """The source of a text that was taken out of a file and saved. Closed once, for example
    because another copy of it is closed, it stays closed: so it no longer goes by the name of the
    file, whose rule its owner may change."""
    rights = ref.rights.model_copy(update={"ai_process": may_read})
    shut = {} if may_read or not is_file(ref) else {"dataset": f"{ref.dataset}, its saved text"}
    return ref.model_copy(update={"rights": rights, **shut})


def is_file(ref: SourceRef) -> bool:
    return ref.provider == "you" and _DATASET.fullmatch(ref.dataset) is not None


def clean_name(name: str) -> str:
    """The last part of the name, without anything that a page or a header could misread."""
    last = re.split(r"[/\\]", name)[-1]
    kept = "".join(c for c in last if c.isprintable() and c not in '<>:"|?*').strip(" .")
    if len(kept) > 200:
        stem, dot, ending = kept.rpartition(".")
        kept = f"{stem[:180]}{dot}{ending[:10]}" if dot else kept[:200]
    return kept or "file"


# Values of other tables


def seal(tenant_id: UUID, place: str, value: object) -> dict:
    """A JSON value for a row of another table, encrypted with the same key as the files. `place`
    says what it is, and it opens only as that. Capital letters and digits only, so that nothing
    which removes keys from texts can take a piece out of it."""
    held = _encrypt(json.dumps(value, ensure_ascii=False).encode(), tenant_id, place, "value")
    return {"sealed": base64.b32encode(held).decode(), "place": place}


def unseal(tenant_id: UUID, held: dict, place: str) -> object:
    """Raises `Locked` with a plain reason."""
    try:
        content = base64.b32decode(held["sealed"])
        return json.loads(_decrypt(content, tenant_id, place, "value"))
    except (KeyError, TypeError, ValueError, RuntimeError):
        raise Locked(
            f"what is saved here cannot be opened: it was changed, or {KEY_FILE} in the data "
            "folder is not the key it was saved with. Put that file back from your backup"
        ) from None


def opened(tenant_id: UUID, value: object) -> object:
    """The same value with everything sealed in it opened, for the page of its owner."""
    if isinstance(value, dict):
        if value.keys() == {"sealed", "place"}:
            return unseal(tenant_id, value, value["place"])
        return {k: opened(tenant_id, v) for k, v in value.items()}
    return [opened(tenant_id, v) for v in value] if isinstance(value, list) else value


# The key


def need_key(conn: psycopg.Connection, *, make: bool = False) -> None:
    """Raises `KeyLost` when there are files and no key. `make`: the first file makes the key."""
    if _place().exists():
        return
    if conn.execute("SELECT auth.files_exist() AS some").fetchone()["some"]:
        raise KeyLost
    if make:
        _make(_place())


def _place() -> Path:
    if _folder is None:
        raise RuntimeError("the file store was not told where its key is")
    return _folder / KEY_FILE


def mark(text: str) -> str:
    """A keyed mark that says whether two numbers are the same, without keeping them. Letters only,
    so that nothing takes it for a number.

    Without a key no file was ever kept here, so no mark is saved that it could have to meet. The
    text itself then serves; it is compared in memory only."""
    if _folder is None or not _place().exists():
        return f"-{text}"
    held = hmac.new(_key(), b"account\0" + text.encode(), "sha256").hexdigest()[:32]
    return held.translate(str.maketrans("0123456789", "ghijklmnop"))


def _key() -> bytes:
    return _load(_place())


@cache
def _load(path: Path) -> bytes:
    if not path.exists():
        raise KeyLost
    if path.stat().st_mode & 0o077:
        path.chmod(0o600)
    key = path.read_bytes()
    if len(key) != KEY_BYTES:
        raise RuntimeError(damaged(path))
    return key


def damaged(path: Path) -> str:
    return f"{path} is damaged. Put it back from your backup"


def _make(path: Path) -> None:
    """Written whole under another name first, so that nobody reads half a key."""
    handle, made = tempfile.mkstemp(dir=path.parent, prefix=".key-")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(secrets.token_bytes(KEY_BYTES))
        with contextlib.suppress(FileExistsError):  # Another program of Finbuzz was first.
            os.link(made, path)
    finally:
        os.unlink(made)


def _bound(tenant_id: UUID, file_id: UUID | str, part: str) -> bytes:
    return f"{tenant_id}:{file_id}:{part}".encode()


def _encrypt(content: bytes, tenant_id: UUID, file_id: UUID | str, part: str) -> bytes:
    nonce = secrets.token_bytes(_NONCE)
    return nonce + AESGCM(_key()).encrypt(nonce, content, _bound(tenant_id, file_id, part))


def _decrypt(held: bytes, tenant_id: UUID, file_id: UUID | str, part: str) -> bytes:
    try:
        return AESGCM(_key()).decrypt(
            held[:_NONCE], held[_NONCE:], _bound(tenant_id, file_id, part)
        )
    except (InvalidTag, ValueError):  # ValueError: less than a whole piece is left of it.
        raise RuntimeError(
            f"a file cannot be opened: it is damaged, or {KEY_FILE} is not its key"
        ) from None
