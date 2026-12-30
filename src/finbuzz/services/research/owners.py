"""Reads who the promoters of a company are out of its own filing, each with page and words.

Indian filings name them in fixed forms: the table "Shares held by promoters" of an annual report,
the shareholding pattern, the offer document, and, in reports from before that table was asked for,
the note on related parties. Only these are read, by exact patterns and without a model. A person
who is called a promoter anywhere else, such as a competitor's, is not taken over.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace

from finbuzz.services.research import owner_tables
from finbuzz.services.research.owner_names import (
    FIRM,
    alike,
    clean,
    is_firm,
    is_name,
    key,
    perhaps,
    written,
)
from finbuzz.services.research.owner_tables import Owner, Role

__all__ = ["Owner", "Read", "Role", "alike", "is_firm", "key", "perhaps", "read", "written"]

_NONE = re.compile(
    r"[^.]*\b(?:do(?:es)?\snot\shave|has\sno|have\sno|there\s(?:is|are)\sno)\b[^.]{0,30}"
    r"\bidentifiable\spromoters?\b[^.]*\.?",
    re.I,
)
_LIST = re.compile(
    r"\b(?:our\spromoters?|promoters?\sof\s(?:our|the)\scompany)\s?"
    r"(?:(?:,\s?)?namely,?\s|(?:is|are)\s|:\s?)(?!not\b|our\b|also\b|the\b|entitled\b)(.{3,600})",
    re.I | re.S,
)
_FIRST = re.compile(
    r"(?:^|[.\n]\s?)([^.\n]{3,400}?)\s(?:are|is)\s(?:the\s)?promoters?\sof\s(?:our|the)\scompany\b",
    re.I,
)
# In a list of names a full stop ends the list, unless it stands behind an initial or a title.
_ENDS = re.compile(
    r"(?<!\b[A-Z])(?<!\bMr)(?<!\bDr)(?<!\bMrs)(?<!\bMs)(?<!\bSmt)(?<!\bLtd)(?<!\bPvt)\.(?:\s|$)"
    r"|[;:\n]|\s\(|\bwho\b|\bas\son\b|\bcollectively\b|,\s(?!and\b)(?-i:[a-z])", re.I,
)  # fmt: skip
_CAPITAL_ENDS = re.compile(
    r"\s(?:INITIAL|PUBLIC|DETAILS|OFFER|ISSUE|FRESH|TYPE|THE|THIS|OUR)\b.*", re.S
)


@dataclass
class Read:
    owners: list[Owner] = field(default_factory=list)
    none_said: tuple[int | None, str] | None = None
    """The company says that nobody is its promoter: page and words."""
    unsure: list[int] = field(default_factory=list)
    """Pages with a table that may be about promoters. Not read, because that is not certain."""

    @property
    def says(self) -> bool:
        return bool(self.owners or self.none_said)


def read(pieces: Sequence[dict]) -> Read:
    """`pieces` are the saved parts of one filing: page, section and text, in order."""
    made, listed, partly = Read(), [], []
    group, deals = [], []
    for n, piece in enumerate(pieces):
        if rows := owner_tables.rows_of(piece["text"]):
            if (sure := owner_tables.about_promoters(pieces, n, rows)) is None:
                made.unsure.append(piece["page"])
            elif sure:
                found = partly if owner_tables.of_others(piece) else made.owners
                found += owner_tables.holders(piece, rows)
            else:
                group = group or list(owner_tables.in_group(piece, rows))
                deals += owner_tables.in_deals(piece, rows)
            continue
        if made.none_said is None and (m := _NONE.search(piece["text"])):
            made.none_said = (piece["page"], " ".join(m[0].split()))
        listed += _named(piece)
    made.owners = _once(listed, made.owners, partly) or _once(group or deals, [], [])
    if made.owners:
        made.none_said = None
    return made


def _once(listed: Sequence[Owner], held: Sequence[Owner], partly: Sequence[Owner]) -> list[Owner]:
    """Each owner once. A list says who is a promoter, a table how much each one holds, and in an
    Indian table the newest year stands first. `partly`: a table that names others too."""
    made: list[Owner] = []
    for one in listed:
        if not any(alike(one.name, o.name) for o in made):
            made.append(one)
    named = len(made)
    for one in [*held, *partly]:
        at = next((n for n, o in enumerate(made) if alike(one.name, o.name)), None)
        if at is None and one not in partly:
            made.append(one)
        elif at is not None and not made[at].percent and one.percent:
            role = made[at].role if at < named else one.role
            made[at] = replace(one, name=made[at].name, role=role)
    return made


# Lists of names


def _named(piece: dict) -> list[Owner]:
    text, found = piece["text"], []
    lists = [(m[1], m[0]) for m in _FIRST.finditer(text)]
    for m in _LIST.finditer(text):
        names = _ENDS.split(m[1], maxsplit=1)[0]
        if names[:12].isupper():
            names = _CAPITAL_ENDS.sub("", names)
            names = re.sub(r"\s[^\s,]*[a-z].*", "", names, flags=re.S)  # An ordinary line follows.
        lists.append((names, m[0][: m.start(1) - m.start() + len(names)]))
    for names, words in lists:
        split = _apart(names)
        # One part that is no name means that this is a sentence and no list.
        if split and all(is_name(n) for n in split):
            quote = " ".join(words.split()).lstrip(". ")
            found += [Owner(n, "promoter", "", False, piece["page"], quote) for n in split]
    return found


def _apart(names: str) -> list[str]:
    parts = [p.strip() for p in names.split(",") if p.strip()]
    if not parts:
        return []
    last = re.sub(r"^and\s", "", parts.pop(), flags=re.I)
    one, _, other = _last_and(last)
    parts += [one, other] if other else [last]
    # "Shah Holdings, LLP" is one name.
    joined: list[str] = []
    for part in parts:
        if joined and re.fullmatch(FIRM, part, re.I):
            joined[-1] += f" {part}"
        else:
            joined.append(part)
    return [clean(p) for p in joined]


def _last_and(text: str) -> tuple[str, str, str]:
    """ "A Rao and B Rao" are two. "Mahindra and Mahindra Limited" is one."""
    cut = re.split(r"\s(?:and|&)\s", text, flags=re.I)
    if len(cut) < 2 or (len(cut) == 2 and len(cut[0].split()) == 1 and is_firm(cut[1])):
        return text, "", ""
    if len(cut) > 2 and is_firm(cut[-1]) and len(cut[-2].split()) == 1:
        return " and ".join(cut[:-2]), "and", f"{cut[-2]} and {cut[-1]}"
    return " and ".join(cut[:-1]), "and", cut[-1]
