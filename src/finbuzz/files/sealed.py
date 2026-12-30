"""Large contents, encrypted piece by piece, so that nothing readable is ever written to the disk.

The key comes from a password and a salt. Every piece is checked when it is opened, knows its place
and its name, and only the last one says that it is the last. So a changed, moved, swapped or
missing piece is found.
"""

from __future__ import annotations

import os
import secrets
import struct
from pathlib import Path
from types import TracebackType
from typing import Self

from argon2.low_level import Type, hash_secret_raw
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PIECE = 2**20
_TAG = 16
_START = 7


class Damaged(RuntimeError):
    """What was read is not what was written, or the password is another one."""


def key_from(password: str, salt: bytes) -> bytes:
    """Slow on purpose: 64 MB and a part of a second for each guess (RFC 9106)."""
    return hash_secret_raw(
        password.encode(), salt, time_cost=3, memory_cost=2**16, parallelism=4, hash_len=32,
        type=Type.ID,
    )  # fmt: skip


def _nonce(start: bytes, place: int, last: bool) -> bytes:
    return start + struct.pack(">I?", place, last)


class Sealer:
    """A file to write to. Left with an error, it has no last piece and never opens as whole."""

    def __init__(self, path: Path, key: bytes) -> None:
        self._file = os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb")
        self._name, self._key, self._place = path.name.encode(), AESGCM(key), 0
        self._start, self._left = secrets.token_bytes(_START), b""
        self._file.write(self._start)

    def write(self, data: bytes) -> int:
        self._left += data
        while len(self._left) > PIECE:
            self._piece(self._left[:PIECE], last=False)
            self._left = self._left[PIECE:]
        return len(data)

    def _piece(self, data: bytes, last: bool) -> None:
        nonce = _nonce(self._start, self._place, last)
        self._file.write(self._key.encrypt(nonce, data, self._name))
        self._place += 1

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self, kind: type | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        with self._file:
            if kind is None:
                self._piece(self._left, last=True)
                self._file.flush()
                os.fsync(self._file.fileno())


class Opener:
    """The same file, to read from. Raises `Damaged` before it gives a piece that is not right."""

    def __init__(self, path: Path, key: bytes) -> None:
        try:
            self._file = path.open("rb")
        except OSError:
            raise Damaged(f"{path.name} is missing in the backup, or cannot be read") from None
        self._name, self._key, self._place = path.name, AESGCM(key), 0
        self._start = self._file.read(_START)
        self._next, self._held, self._over = self._file.read(PIECE + _TAG), b"", False

    def read(self, size: int = -1) -> bytes:
        while not self._over and (size < 0 or len(self._held) < size):
            self._held += self._piece()
        size = len(self._held) if size < 0 else size
        given, self._held = self._held[:size], self._held[size:]
        return given

    def _piece(self) -> bytes:
        now, self._next = self._next, self._file.read(PIECE + _TAG)
        self._over = not self._next
        try:
            nonce = _nonce(self._start, self._place, self._over)
            made = self._key.decrypt(nonce, now, self._name.encode())
        except (InvalidTag, ValueError):
            raise Damaged("the password is not the one of this backup, or the backup is damaged "
                          f"({self._name})") from None  # fmt: skip
        self._place += 1
        return made

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self._file.close()
