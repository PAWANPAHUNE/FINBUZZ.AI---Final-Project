"""What a filing is made of: its sentences, and the rows of its tables with what belongs to them."""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from functools import lru_cache

from finbuzz.files import headers
from finbuzz.harness import proof_text
from finbuzz.services.research import same_words
from finbuzz.services.research.same_words import stems

Phrase = tuple[str, ...]
_NO_THING = re.compile(r"\b(?:statements?|accounts?)\s+of\s+profits?\s+(?:and|&|or)\s+loss\b", re.I)
"""The name of the statement is no profit and no loss."""
TOTAL = re.compile(r"^\W*(?:grand\s+|sub[- ]?)?total\b", re.I)
_NO_UNIT = re.compile(
    r"\bratio\b|\bper (?:equity )?share\b|%|\bmargin\b|\b(?:number|no\.) of\b|\beps\b|"
    r"\bpercent",
    re.I,
)
"""Rows that are not counted in the unit of their table."""
_LETTERS = re.compile(r"[^\W\d_]{2}")
_ITEM = re.compile(r"\s*(?:[•▪●➢✓–-]|\(?(?:\d{1,2}|[a-zA-Z]|[ivx]{1,4})[.)])\s")
_LEANS = re.compile(
    r"(?:(?:and|so|but)\s+)?(?:now|this|these|that|those|it|they|of this|of these|which)\b", re.I
)
"""How a sentence begins that says nothing without the one before it."""
LONG = 300


@dataclass(frozen=True)
class Unit:
    """One sentence, or one row of a table."""

    piece: int
    place: int
    text: str
    row: bool
    label: str
    group: str = ""
    """The row above that names what the rows below it belong to."""
    head: tuple[str, ...] = ()
    unit: str = ""
    section: str = ""
    page: int | None = None
    own: Phrase = ()
    around: frozenset[str] = frozenset()
    over: tuple[Phrase, ...] = ()
    """The heading and the row above, each as its words."""
    before: Phrase = ()
    """The two sentences before it."""


def units_of(pieces: Sequence[dict]) -> list[Unit]:
    """`pieces` have number, section, page and text, as they are saved."""
    return [
        u for p in pieces for u in _units(p["number"], p["section"] or "", p["page"], p["text"])
    ]


@lru_cache(12_000)
def _units(number: int, section: str, page: int | None, text: str) -> tuple[Unit, ...]:
    lines = text.split("\n")
    # A table begins with its unit, which has no cells, and goes on with its header.
    if sum(" | " in x for x in lines) >= max(1, len(lines) - 1):
        return tuple(_rows(number, section, page, lines))
    made: list[Unit] = []
    about, over = frozenset(stems(section)), _headings(section)
    for text in _said(lines):
        for sentence in text:
            made.append(Unit(
                number, len(made), sentence, False, sentence, section=section, page=page,
                own=named(sentence), around=about, over=over,
                before=tuple(w for u in made[-2:] for w in u.own),
            ))  # fmt: skip
    return tuple(made)


def _said(lines: Sequence[str]) -> Iterator[list[str]]:
    """The sentences of each line. One that leans on the sentence before stays with it, and what a
    colon announces is also given together with its list."""
    for at, line in enumerate(lines):
        found: list[str] = []
        for _, sentence in proof_text.whole(line):
            if found and _LEANS.match(sentence) and len(found[-1]) + len(sentence) < LONG:
                found[-1] = f"{found[-1].rstrip()} {sentence}"
            else:
                found.append(sentence)
        if found and found[-1].rstrip().endswith((":", ":-")):
            for item in lines[at + 1 :]:
                if not _ITEM.match(item) or len(found[-1]) + len(item) > LONG:
                    break
                found[-1] = f"{found[-1].rstrip()} {item.strip()}"
        yield found


def named(text: str) -> Phrase:
    return tuple(stems(_NO_THING.sub(" ", text)))


def _headings(*texts: str) -> tuple[Phrase, ...]:
    """The last part of "Accounts › 12 Contingent liabilities · FY2025", without its number."""
    made = []
    for text in texts:
        last = text.split(" · ")[0].split(" › ")[-1]
        said = tuple(w for w in named(last) if not w[0].isdigit() and len(w) > 1)
        if said:
            made.append(said)
    return tuple(made)


def _rows(number: int, section: str, page: int | None, lines: list[str]) -> list[Unit]:
    unit = lines[0] if " | " not in lines[0] else ""
    rows = [x.split(" | ") for x in lines[1 if unit else 0 :]]
    titled = headers.is_title(rows[0]) if rows else False
    top = headers.count(rows) if len(rows) > 1 and not titled else 0
    head = _head(rows[:top])
    about = frozenset(stems(f"{section} {head[0] if head else ''}"))
    made: list[Unit] = []
    group, before, groups, last = "", "", [], False
    for row in rows[top if head else 0 :]:
        label = next((c for c in row if _LETTERS.search(c)), "")
        alone = not any(c.strip() for c in row[1:])
        if last and not alone and label == row[0] and label[:1].islower():
            # The name of this row began on the line above it.
            row = [f"{groups.pop()} {label}", *row[1:]]
            label, group = row[0], before
        if titled and headers.is_title(row):
            group, groups, alone = _cut(label), [], True
        elif alone:
            before = group
            group = f"{group} – {row[0]}" if last and len(group) < 80 else row[0]
            groups.append(row[0])
        elif TOTAL.match(label) and groups:
            group, groups = groups[0], []  # The sum of all that stands above.
        last = alone
        made.append(Unit(
            number, len(made), " | ".join(row), True, label, "" if alone else group, head, unit,
            section, page, named(" ".join(row)), about | frozenset(stems(group)),
            _headings(section, *group.split(" – "), *head[:1]),
        ))  # fmt: skip
    return made


def _cut(text: str) -> str:
    return text if len(text) <= 80 else f"{text[:60].rsplit(' ', 1)[0]} …"


def _head(rows: list[list[str]]) -> tuple[str, ...]:
    """The text over each column. Empty when the first row already has figures."""
    if not rows:
        return ()
    head = headers.join(rows)
    if head is None:
        wide = max(map(len, rows))
        full = [[*r, *[""] * (wide - len(r))] for r in rows]
        head = [" ".join(r[n] for r in full if r[n]) for n in range(wide)]
    return () if any(map(headers.is_figure, head[1:])) else tuple(head)


def columns(phrases: Sequence[Phrase], u: Unit, *, words: bool = False) -> list[int]:
    """The columns with an amount, or with any words, whose heading is one of these names."""
    cells = u.text.split(" | ")
    return [
        n for n, over in enumerate(_heads(u.head))
        if n < len(cells) and cells[n] != u.label
        and re.search((r"\w" if words else r"\d") if n else r"\b20\d\d\b", cells[n])
        and any(set(p) <= set(over) and beside(p, over) for p in phrases)
    ]  # fmt: skip


@lru_cache(4_000)
def _heads(head: tuple[str, ...]) -> tuple[Phrase, ...]:
    return tuple(named(x) for x in head)


def beside(phrase: Phrase, own: Phrase) -> bool:
    """Whether the words stand side by side, as in the name of a thing."""
    if len(phrase) == 1:
        return phrase[0] in own
    for at, w in enumerate(own):
        if w in phrase:
            window = own[at : at + len(phrase) + 2]
            if all(x in window for x in phrase):
                return True
    return False


_WHEN = frozenset(
    stems("""
i ii iii iv v vi vii viii ix x during ended end january february march april may june july august
september october november december
""")
)
"""What a heading says besides its name: its number and its period."""


def is_named(phrase: Phrase, heading: Phrase) -> bool:
    """The heading is this name and little else."""
    rest = [
        w for w in heading
        if w not in phrase and not same_words.is_small(w) and w not in _WHEN and not w[0].isdigit()
    ]  # fmt: skip
    return set(phrase) <= set(heading) and len(rest) <= 1


def with_next(u: Unit, after: Unit) -> Unit | None:
    """The sentence with the one that follows it, when both are short."""
    if u.row or after.row or (u.piece, u.place + 1) != (after.piece, after.place):
        return None
    if len(u.text) + len(after.text) > LONG:
        return None
    text = f"{u.text.rstrip()} {after.text.strip()}"
    return replace(u, text=text, label=text, own=u.own + after.own)


def shown(u: Unit, asked: Sequence[Sequence[Phrase]] = ()) -> str:
    """The sentence, or the row with the heading of each column and its unit. Of a row in a table
    whose columns are the thing that was asked for, only those columns. `asked`: the names of each
    thing, the most important first."""
    if not u.row:
        return u.text
    name = f"{u.group} – {u.label}" if u.group and u.group != u.label else u.label
    only = next((found for names in asked if (found := columns(names, u, words=True))), [])
    said = []
    for n, cell in enumerate(u.text.split(" | ")):
        if cell == u.label or not cell.strip() or (only and n not in only):
            continue
        over = u.head[n].strip() if n < len(u.head) else ""
        said.append(f"{over}: {cell}" if over and over != cell else cell)
    unit = f" ({u.unit.strip('() ')})" if u.unit and not _NO_UNIT.search(u.label) else ""
    return f"{name}{unit} — {'; '.join(said)}" if said else name
