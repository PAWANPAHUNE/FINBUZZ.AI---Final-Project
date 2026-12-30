"""Hindi for the fixed words of a report.

Every Hindi sentence was written beforehand and stands in hindi.yaml. No model translates: code
cannot tell a right translation from one that turns a loss into a gain. What is not in the list
stays English, and the report says so."""

from __future__ import annotations

import re
from collections.abc import Iterable
from functools import cache
from pathlib import Path

import yaml

from finbuzz.services.reports.place import SLOT, Figure, Line, Name, Piece, cut, shown
from finbuzz.services.words import exact

FILE = Path(__file__).with_name("hindi.yaml")
_LATIN = re.compile(r"[A-Za-z]{2,}")


@cache
def words() -> dict[str, dict[str, str]]:
    return yaml.safe_load(FILE.read_text(encoding="utf-8"))


@cache
def _open(kind: str) -> list[tuple[re.Pattern[str], str]]:
    """Texts with one place for a name, such as "Limit on {}". The one that says most is first."""
    held = [(e, h) for e, h in words()[kind].items() if "{}" in e]
    return [
        (re.compile("(.+)".join(re.escape(p) for p in english.split("{}"))), hindi)
        for english, hindi in sorted(held, key=lambda x: -len(x[0]))
    ]


def _find(kind: str, text: str) -> str | None:
    if whole := words()[kind].get(text):
        return whole
    for rule, hindi in _open(kind):
        if inside := rule.fullmatch(text):
            return hindi.replace("{}", words()["labels"].get(inside[1], exact(inside[1])))
    return None


class English:
    code = "en"
    missing: tuple[str, ...] = ()

    def label(self, text: str) -> str:
        return exact(text)

    def unit(self, text: str) -> str:
        return text

    def line(self, line: Line) -> tuple[Piece, ...]:
        return _plain(line)

    def figure(self, figure: Figure) -> str:
        return shown(figure, self.label, self.unit)


class Hindi(English):
    code = "hi"

    def label(self, text: str) -> str:
        return self.known_label(text) or exact(text)

    def known_label(self, text: str) -> str | None:
        if not text or (found := _find("labels", text)):
            return found if text else ""
        line = in_label(text)
        hindi = self.known(line.template)
        return hindi and "".join(p if isinstance(p, str) else p.seen for p in line.said_as(hindi))

    def unit(self, text: str) -> str:
        return words()["units"].get(text, text)

    def line(self, line: Line) -> tuple[Piece, ...]:
        template = line.template
        found = self.known(template)
        return line.said_as(found) if found else _plain(line)

    def known(self, template: str) -> str | None:
        """None when there is no Hindi for it, so the English stays."""
        if not _LATIN.search(SLOT.sub("", template)):
            return template
        text = template.strip()
        return _find("sentences", text) or _find("labels", text)


def _plain(line: Line) -> tuple[Piece, ...]:
    """The words as they were saved. They may be a model's, so hidden signs are made visible."""
    return tuple(exact(p) if isinstance(p, str) else p for p in line.pieces)


def in_label(text: str) -> Line:
    """A label with its few digits, such as "200-day", taken out."""
    return cut(text, (), Name)


def stay_english(lines: Iterable[Line], labels: Iterable[str]) -> int:
    """How many texts have no Hindi."""
    tongue = Hindi()
    left = {in_label(t).template for t in labels if tongue.known_label(t) is None}
    return len(left | {x.template for x in lines if tongue.known(x.template) is None})
