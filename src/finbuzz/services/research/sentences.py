"""What two versions of a document say differently. Rules only: no model takes part."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Literal

from finbuzz.harness import proof_text

ALIKE = 0.6
"""Part of the words that two sentences share, in order, to be one sentence that was changed."""
_SHORTEST = 4
_CANDIDATES = 6
_COMMON = 40
"""A word in more sentences than this says little about which ones belong together."""
_FIGURE = re.compile(r"\d[\d,.]*")
_WORD = re.compile(r"\w+")
WATCH = re.compile(
    r"\b(?:going concern|material weakness|qualified opinion|emphasis of matter|adverse opinion|"
    r"disclaimer of opinion|litigation|contingent|related part(?:y|ies)|pledge[ds]?|default(?:ed)?|"
    r"restat(?:ed|ement)|fraud|resign(?:ed|ation)|impairment|write[- ]?offs?|customer|"
    r"accounting polic(?:y|ies)|auditors?|penalt(?:y|ies)|show cause|investigation|covenants?)\b",
    re.I,
)
"""Words whose change deserves the first look. Our own list."""


@dataclass(frozen=True)
class Line:
    text: str
    page: int | None
    section: str


@dataclass(frozen=True)
class Difference:
    kind: Literal["changed", "new", "gone"]
    old: Line | None
    new: Line | None

    @property
    def figures(self) -> bool:
        """The same sentence with another figure."""
        return self.kind == "changed" and _figures(self.old.text) != _figures(self.new.text)

    @property
    def watched(self) -> bool:
        return any(WATCH.search(x.text) for x in (self.old, self.new) if x)


def lines(pieces: Iterable[dict]) -> list[Line]:
    """Sentences, and the rows of tables, with their page and section."""
    found = []
    for piece in pieces:
        for block in piece["text"].split("\n"):
            parts = [block] if " | " in block else [s for _, s in proof_text.whole(block)]
            found += [Line(" ".join(p.split()), piece["page"], piece["section"]) for p in parts]
    return [x for x in found if len(_WORD.findall(x.text)) >= _SHORTEST]


def compare(old: Sequence[Line], new: Sequence[Line]) -> list[Difference]:
    """A sentence that only moved is no difference. Those with watched words come first, then in
    the order of the new document, and what is gone last."""
    left, right = _without_same(old, new)
    found, used = [], set()
    index = _index(left)
    for line in right:
        at = _closest(line, left, index, used)
        if at is None:
            found.append(Difference("new", None, line))
        else:
            used.add(at)
            found.append(Difference("changed", left[at], line))
    found += [Difference("gone", x, None) for i, x in enumerate(left) if i not in used]
    return sorted(found, key=lambda d: not d.watched)


def _without_same(old: Sequence[Line], new: Sequence[Line]) -> tuple[list[Line], list[Line]]:
    same = Counter(_key(x) for x in old) & Counter(_key(x) for x in new)
    return _leave(old, Counter(same)), _leave(new, Counter(same))


def _leave(lines: Sequence[Line], same: Counter) -> list[Line]:
    kept = []
    for line in lines:
        key = _key(line)
        if same[key] > 0:
            same[key] -= 1
        else:
            kept.append(line)
    return kept


def _key(line: Line) -> str:
    return " ".join(line.text.lower().split()).rstrip(" .")


def _words(line: Line) -> list[str]:
    return [w.lower() for w in _WORD.findall(line.text)]


def _figures(text: str) -> list[str]:
    return [f.rstrip(".,") for f in _FIGURE.findall(text)]


def _index(lines: Sequence[Line]) -> dict[str, list[int]]:
    found = defaultdict(list)
    for at, line in enumerate(lines):
        for word in set(_words(line)):
            found[word].append(at)
    return found


def _closest(
    line: Line, others: Sequence[Line], index: dict[str, list[int]], used: set[int]
) -> int | None:
    shared: Counter = Counter()
    own = _words(line)
    for word in set(own):
        places = index.get(word, [])
        if len(places) <= _COMMON or len(others) <= _COMMON:
            shared.update(places)
    best, best_score = None, ALIKE
    for at, _ in sorted(shared.items(), key=lambda x: (-x[1], x[0]))[:_CANDIDATES]:
        if at in used:
            continue
        # Words that only fill figures would make two rows of a table look alike.
        score = SequenceMatcher(None, _words(others[at]), own, autojunk=False).ratio()
        score += 0.05 * (others[at].section == line.section)
        if score > best_score:
            best, best_score = at, score
    return best
