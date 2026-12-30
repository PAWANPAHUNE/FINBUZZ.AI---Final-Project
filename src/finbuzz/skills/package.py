"""Reads and writes .skill files: a zip with SKILL.md and its further files in one folder.

What comes in is only text in a table. Nothing is unpacked to the disk and nothing runs.
"""

from __future__ import annotations

import base64
import io
import re
import zipfile
import zlib
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass, field

import yaml

from finbuzz.upstream import source

MOST_BYTES = 3_000_000
MOST_FILES = 200
FIRST = "SKILL.md"
BINARY = "base64:"
NAME = re.compile(r"[a-z0-9][a-z0-9-]{1,62}")
_WHEN = (1980, 1, 1, 0, 0, 0)
"""The same content gives the same file, on any day."""


class BadPackage(ValueError):
    """This file is not a skill that can be read safely."""


@dataclass(frozen=True)
class Package:
    name: str
    text: str
    """The whole SKILL.md, with its front matter."""
    files: Mapping[str, str] = field(default_factory=dict)

    @property
    def line(self) -> str:
        said = " ".join(str(_front(self.text).get("description", "")).split())
        return said[:300]


def read(content: bytes) -> Package:
    if len(content) > MOST_BYTES:
        raise BadPackage(f"it is larger than {MOST_BYTES // 1_000_000} MB")
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as packed:
            held = _files(packed)
    except BadPackage:
        raise
    except (zipfile.BadZipFile, zlib.error, RuntimeError, ValueError, EOFError, OSError) as error:
        raise BadPackage("it is not a .skill file, or it is damaged or locked") from error
    tops = {p.split("/", 1)[0] for p in held}
    if len(tops) == 1 and FIRST not in held:
        held = {p.split("/", 1)[1]: t for p, t in held.items()}
    if FIRST not in held:
        raise BadPackage(f"it has no {FIRST}")
    text = held.pop(FIRST)
    if text.startswith(BINARY):
        raise BadPackage(f"its {FIRST} is not a text")
    name = str(_front(text).get("name", "")).strip()
    if not NAME.fullmatch(name):
        raise BadPackage("its name must be small letters, digits and hyphens")
    made = Package(name, text, held)
    if not made.line:
        raise BadPackage("it has no description")
    if not _can_be_kept(made.line):
        raise BadPackage("its description holds signs that are not text")
    return made


def write(package: Package) -> bytes:
    held = {f"{package.name}/{FIRST}": package.text} | {
        f"{package.name}/{p}": t for p, t in package.files.items()
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as packed:
        for path, text in sorted(held.items()):
            packed.writestr(zipfile.ZipInfo(path, _WHEN), as_bytes(text))
    return out.getvalue()


def original(name: str) -> Package:
    """An original skill as it is, without the part for India."""
    start = f"skills/{name}/"
    held = {p.removeprefix(start): as_text(source.read(p)) for p in source.paths(name)}
    return Package(name, held.pop(FIRST), held)


def _files(packed: zipfile.ZipFile) -> dict[str, str]:
    listed = [i for i in packed.infolist() if not i.is_dir()]
    if len(listed) > MOST_FILES or sum(i.file_size for i in listed) > MOST_BYTES:
        raise BadPackage("it holds too many files, or they are too large")
    found, size = {}, 0
    for info in listed:
        path = info.filename
        if path.startswith("/") or "\\" in path or ".." in path.split("/") or ":" in path:
            raise BadPackage("one of its files wants to be somewhere else on this computer")
        if path in found or (info.external_attr >> 28) == 0o12:
            raise BadPackage("it holds a link or the same file twice")
        with packed.open(info) as file:  # The size in the list can be a lie.
            content = file.read(MOST_BYTES - size + 1)
        size += len(content)
        if size > MOST_BYTES:
            raise BadPackage("its files are too large")
        found[path] = as_text(content)
    return found


def as_text(content: bytes) -> str:
    """A picture is kept as letters. No model reads it and nothing opens it."""
    with suppress(UnicodeDecodeError):
        text = content.decode("utf-8")
        if "\0" not in text and not text.startswith(BINARY):
            return text
    return BINARY + base64.b64encode(content).decode()


def as_bytes(text: str) -> bytes:
    held = text.removeprefix(BINARY)
    return text.encode() if held == text else base64.b64decode(held)


def _can_be_kept(line: str) -> bool:
    return not re.search("[\0\ud800-\udfff]", line)


class _Plain(yaml.SafeLoader):
    """Without names for parts: a few lines of them can unfold to more than the memory holds."""

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            raise yaml.YAMLError("a part that repeats another part")
        return super().compose_node(parent, index)


def _front(text: str) -> dict:
    parts = re.match(r"---\r?\n(.*?)\r?\n---\r?\n", text, re.DOTALL)
    try:
        held = yaml.load(parts[1], Loader=_Plain) if parts else None
    except (yaml.YAMLError, ValueError, RecursionError) as error:
        raise BadPackage("the first lines of SKILL.md cannot be read") from error
    return held if isinstance(held, dict) else {}
