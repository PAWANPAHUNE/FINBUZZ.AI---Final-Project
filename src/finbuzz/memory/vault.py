"""The Obsidian folder: safe reading and writing of notes in it and in the folders below it.

Every file is opened through the folder itself and links are never followed, so nothing outside
the folder can be read or written, even if a file is swapped at the wrong moment. A file is
replaced or deleted only while it is exactly what the caller saw last.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import stat
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import UUID

from finbuzz.core.db import storable
from finbuzz.memory.places import places
from finbuzz.memory.records import Refused

LARGEST = 40_000
MOST_FILES = 5000
DEEPEST = 10
BELOW = "%% finbuzz: the lines below are written by Finbuzz and are not read back %%"
LINK = "it is a link, or a file with a second name elsewhere"
FOLDER = "it is a folder"
LARGE = "it is too large to read"
NOT_TEXT = "it is not plain text"
TOO_MANY = f"there are more than {MOST_FILES:,} files"
_ID = re.compile(r"^finbuzz: ([0-9a-f-]{36})\s*$", re.MULTILINE)
_UNSAFE = re.compile(r"[\\/:*?\"<>|#^\[\]\x00-\x1f\x7f]+")
_KEY = re.compile(r"([\w-]+):")
_OURS = ("finbuzz", "version", "type", "status", "known_from", "true_from", "true_to", "source")


@dataclass(frozen=True)
class Page:
    """What a person can change in a file: the title and the text, and lines of their own at the
    top."""

    note_id: UUID | None
    title: str
    text: str
    top: tuple[str, ...] = ()
    """Lines in the front matter that Finbuzz did not write."""
    ours: tuple[str, ...] = ()
    """The other lines there."""


@dataclass(frozen=True)
class Unread:
    why: str
    note_id: UUID | None = None


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def file_name(title: str, note_id: UUID) -> str:
    words = " ".join(_UNSAFE.sub(" ", title).split()).strip(". ")[:60].strip(". ")
    return f"{words or 'Note'} {str(note_id)[:8]}.md"


@contextmanager
def _folder(make: bool = False) -> Iterator[int | None]:
    """The open folder, or None when there is none yet."""
    place = places().obsidian
    if make:
        place.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        held = os.open(place, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        yield None
        return
    except OSError as error:
        raise Refused("the Obsidian folder is a link or not a folder. Give the real one") from error
    try:
        yield held
    finally:
        os.close(held)


@contextmanager
def _around(folder: int, name: str) -> Iterator[tuple[int, str]]:
    """The open folder that a file lies in, and its bare name. No step may be a link."""
    *way, last = name.split("/")
    opened: list[int] = []
    try:
        for part in way:
            at = opened[-1] if opened else folder
            opened.append(os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=at))
        yield (opened[-1] if opened else folder), last
    finally:
        for one in opened:
            os.close(one)


def _check_name(name: str) -> None:
    if not name.endswith(".md") or any(p == "" or p.startswith(".") for p in name.split("/")):
        raise Refused("that is not a note in the Obsidian folder")


def read_all() -> tuple[dict[str, str], dict[str, Unread]]:
    """Every note by its path in the folder, and the files that were not read, with the reason.
    Hidden folders, such as Obsidian's own trash, do not count."""
    held: dict[str, str] = {}
    unread: dict[str, Unread] = {}
    with _folder() as folder:
        for name, found in _walk(folder, "", 0) if folder is not None else ():
            if isinstance(found, str) and len(held) < MOST_FILES:
                held[name] = found
            else:
                unread[name] = found if isinstance(found, Unread) else Unread(TOO_MANY)
    return held, unread


def _walk(folder: int, before: str, depth: int) -> Iterator[tuple[str, str | Unread]]:
    for name in sorted(os.listdir(folder)):
        if name.startswith("."):
            continue
        path, kind = before + name, os.stat(name, dir_fd=folder, follow_symlinks=False).st_mode
        if name.endswith(".md"):
            found = _read(folder, name)
            if found is not None:
                yield path, found
        elif stat.S_ISDIR(kind) and depth < DEEPEST:
            with _around(folder, f"{name}/x") as (inside, _):
                yield from _walk(inside, f"{path}/", depth + 1)
        elif stat.S_ISLNK(kind) or stat.S_ISDIR(kind):
            yield path, Unread(LINK if stat.S_ISLNK(kind) else FOLDER)


def _read(folder: int, name: str) -> str | Unread | None:
    """None when there is no such file."""
    try:
        file = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
    except FileNotFoundError:
        return None
    except OSError:
        return Unread(LINK)
    try:
        about = os.fstat(file)
        if not stat.S_ISREG(about.st_mode) or about.st_nlink != 1:
            return Unread(FOLDER if stat.S_ISDIR(about.st_mode) else LINK)
        with os.fdopen(file, "rb", closefd=False) as held:
            raw = held.read(LARGEST * 4 + 1)
    finally:
        os.close(file)
    try:
        text = storable(raw.decode("utf-8", "ignore" if len(raw) > LARGEST * 4 else "strict"))
    except UnicodeDecodeError:
        return Unread(NOT_TEXT)
    text = text.replace("\r\n", "\n")
    # The id is still read, so a note that grew too large does not look like one that was removed.
    return Unread(LARGE, read_page(text).note_id) if len(text) > LARGEST else text


def _now(folder: int, name: str) -> str | None:
    """The fingerprint of a file as it is, or None when it is not there."""
    found = _read(folder, name)
    if found is None:
        return None
    return digest(found) if isinstance(found, str) else "cannot be read"


def write(name: str, text: str, expected: str | None) -> bool:
    """Replaces the file in one move. False when it is not what we last saw (`expected` is the
    fingerprint, None for a new file): then a person has just changed it, and it is left alone."""
    _check_name(name)
    with _folder(make=True) as folder:
        try:
            with _around(folder, name) as (at, last):
                if _now(at, last) != expected:
                    return False
                loading = f".finbuzz-{secrets.token_hex(8)}"
                how = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                with os.fdopen(os.open(loading, how, 0o600, dir_fd=at), "w", encoding="utf-8") as f:
                    f.write(text)
                os.replace(loading, last, src_dir_fd=at, dst_dir_fd=at)
                return True
        except (FileNotFoundError, NotADirectoryError):
            # The folder it was in is gone.
            return False


def remove(files: Mapping[str, str]) -> list[str]:
    """Deletes each file that still has its fingerprint. Returns the others that are there."""
    for name in files:
        _check_name(name)
    left = []
    with _folder() as folder:
        for name, expected in files.items() if folder is not None else ():
            try:
                with _around(folder, name) as (at, last):
                    now = _now(at, last)
                    if now == expected:
                        os.unlink(last, dir_fd=at)
                    elif now is not None:
                        left.append(name)
            except (FileNotFoundError, NotADirectoryError):
                continue
    return left


def page(note: dict, links: Iterable[str], top: Iterable[str] = ()) -> str:
    """The file for a note, with your own lines at its top. Values are written as JSON, which is
    valid front matter."""
    about = {
        "version": note["version"], "type": note["type"], "status": note["status"],
        "known_from": str(note["known_from"]),
        "true_from": str(note["true_from"] or ""), "true_to": str(note["true_to"] or ""),
        "source": f"{note['source']['provider']}, {note['source']['dataset']}",
    }  # fmt: skip
    head = [f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in about.items() if v]
    title, text = note["title"], note["text"]
    if note["by_others"]:
        title, text = harmless(title), harmless(text)
    tail = "\n".join(links)
    return (
        "\n".join(["---", f"finbuzz: {note['id']}", *head, *top, "---", "", f"# {title}"])
        + f"\n\n{text}\n\n{BELOW}\n{tail}\n"
    )


# Text that others wrote may not load a picture or run anything when it is opened.
_HARMLESS = (("&lt;", "&amp;lt;"), ("<", "&lt;"), ("![", "!\\["), ("```", "` ` `"))


def harmless(text: str) -> str:
    for as_it_was, safe in _HARMLESS:
        text = text.replace(as_it_was, safe)
    return text


def as_it_was(text: str) -> str:
    """Takes `harmless` back, for a text that comes home."""
    for before, safe in reversed(_HARMLESS):
        text = text.replace(safe, before)
    return text


def read_page(text: str, name: str = "", below: Sequence[str] = ()) -> Page:
    """What a person wrote. `below` holds the lines that Finbuzz put under its mark: every other
    line there is yours and belongs to the text.

    The front matter gives only the note's id. It cannot change a status, a label or a source.
    """
    head, body = "", text
    if text.startswith("---\n") and (end := text.find("\n---", 3)) > 0:
        head, body = text[4 : end + 1], text[end + 4 :].partition("\n")[2]
    found = _ID.search(head)
    body, mark, tail = body.partition(BELOW)
    yours = [line for line in tail.replace(BELOW, "").splitlines() if line not in below]
    if not mark:
        # You took the mark away. The lines under it are still not your words.
        lines = body.rstrip().splitlines()
        while lines and lines[-1] in below:
            lines.pop()
        body = "\n".join(lines)
    body = f"{body.strip()}\n\n{'\n'.join(yours).strip()}".strip()
    title = name.rpartition("/")[2].removesuffix(".md")
    if body.startswith("# "):
        first, _, body = body.partition("\n")
        title = first[2:].strip()
    try:
        note_id = UUID(found[1]) if found else None
    except ValueError:
        note_id = None
    ours, top = _split_top(head)
    return Page(note_id, title, body.strip(), top, ours)


def _split_top(head: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """A line that is indented or begins with a dash belongs to the entry above it."""
    ours: list[str] = []
    top: list[str] = []
    into = top
    for line in head.splitlines():
        if line and not line[0].isspace() and line[0] != "-":
            key = _KEY.match(line)
            into = ours if key and key[1] in _OURS else top
        into.append(line)
    return tuple(ours), tuple(top)
