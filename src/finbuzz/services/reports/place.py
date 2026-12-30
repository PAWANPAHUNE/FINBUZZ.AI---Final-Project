"""The one place that turns a saved value into what a reader sees, in every language.

A sentence is cut into fixed words, figures and names. Only the fixed words are ever translated.
Figures and names are put back by code, so all languages hold the same ones. To use another way of
placing figures, change `shown` and `cut`; nothing else in this service writes a figure.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from finbuzz.services.reports.verify import PARTS
from finbuzz.services.words import exact, show

LANGUAGES = ("en", "hi")
SLOT = re.compile(r"\{\{(\d{1,3})\}\}")


@dataclass(frozen=True)
class Figure:
    """One value of the saved run. `path` says where in the run it stands."""

    ref: str
    value: object
    unit: str
    origin: str
    path: tuple[str | int, ...]
    said: bool = False
    """It stands in a sentence. The value is then the very characters of the sentence."""


@dataclass(frozen=True)
class Name:
    """A name from the data or from the user. It is shown as it is and never read as words."""

    text: str

    @property
    def seen(self) -> str:
        """With its hidden signs and line breaks made visible."""
        return exact(self.text)


Piece = str | Figure | Name


@dataclass(frozen=True)
class Line:
    pieces: tuple[Piece, ...]

    @property
    def template(self) -> str:
        """The fixed words, with {{1}} and so on where code puts something in."""
        parts, number = [], 0
        for piece in self.pieces:
            if isinstance(piece, str):
                parts.append(piece)
            else:
                number += 1
                parts.append(f"{{{{{number}}}}}")
        return "".join(parts)

    @property
    def placed(self) -> list[Figure | Name]:
        return [p for p in self.pieces if not isinstance(p, str)]

    def said_as(self, template: str) -> tuple[Piece, ...]:
        """The same figures and names in the words of another language."""
        placed, made, at = self.placed, [], 0
        for slot in SLOT.finditer(template):
            made += [template[at : slot.start()], placed[int(slot[1]) - 1]]
            at = slot.end()
        return tuple(p for p in (*made, template[at:]) if p != "")


def shown(figure: Figure, label: Callable[[str], str], unit: Callable[[str], str]) -> str:
    """The figure for a reader. `label` and `unit` give the words of the language."""
    if figure.said:
        return str(figure.value)
    text = show(figure.value, figure.unit)
    word = unit(figure.unit)
    # "1 share": the one of a unit has its word in the other language, too.
    for said in (figure.unit, *([figure.unit.removesuffix("s")] if word != figure.unit else [])):
        if said and text.endswith(f" {said}"):
            return f"{text.removesuffix(said)}{word}"
    return text if any(c.isdigit() for c in text) else label(text)


def cut(text: str, names: Iterable[str], figure: Callable[[str], Figure]) -> Line:
    """Takes a sentence apart. `figure` gives each number in it a reference."""
    known = "|".join(re.escape(n) for n in sorted(set(names), key=len, reverse=True) if n)
    # A name never takes a piece out of a longer figure, so what is left of a figure is whole.
    before = r"(?<!\w)(?!(?:(?<=\d[.,:-])|(?<=[₹$+−-]))\d)"
    around = rf"{before}(?:{known})(?!\w)(?!(?<=\d)(?:%|[.,:-]\d))"
    parts = [*([("name", around)] if known else []), *PARTS]
    rule = re.compile("|".join(f"(?P<p{n}>{r})" for n, (_, r) in enumerate(parts)))
    pieces: list[Piece] = []
    at = 0
    for m in rule.finditer(text):
        kind = parts[int(m.lastgroup[1:])][0]
        pieces += [text[at : m.start()], Name(m[0]) if kind == "name" else figure(m[0])]
        at = m.end()
    return Line(tuple(p for p in (*pieces, text[at:]) if p != ""))
